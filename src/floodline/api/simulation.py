"""The live demo: feed the development reports into a separate database.

Model replies are replayed from saved runs, so the feed calls no model and needs no
API key or .env. Only the report texts are used from the datasets, not the labels'
expected answers.
"""

import hashlib
import json
import logging
import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from floodline.ai.client import ChatModel, Message
from floodline.api.actions import now
from floodline.graph.review import ReviewService
from floodline.schemas.report import Report, load_labeled_reports
from floodline.storage import Store

_log = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parents[3]
_DATASETS = tuple(
    _ROOT / "data" / "reports" / name for name in ("dev_01.jsonl", "dev_02.jsonl")
)
_REPLIES = tuple(
    _ROOT / "evaluation" / "results" / name
    for name in ("m8_dev_replies.jsonl", "m8_dev_compare_replies.jsonl")
)
DB_NAME = "floodline-sim.db"
TOTAL = 30
_SUFFIXES = ("", "-wal", "-shm", "-journal")


def _hash_messages(messages: list[Message]) -> str:
    # Must stay the same as hash_messages in evaluation/evaluate.py
    data = json.dumps(messages, sort_keys=True)
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def _replay_model() -> ChatModel:
    """A ChatModel that answers from the saved runs, and "" for anything else."""
    saved: dict[str, list[str]] = {}
    for path in _REPLIES:
        with open(path, encoding="utf-8-sig") as file:
            for line in file:
                if line.strip():
                    record = json.loads(line)
                    replies = saved.setdefault(record["messages_sha256"], [])
                    replies.extend(record["replies"])

    def complete(messages: list[Message]) -> str:
        replies = saved.get(_hash_messages(messages))
        if not replies:
            return ""
        # In saved order for a retry, then the last one again
        return replies.pop(0) if len(replies) > 1 else replies[0]

    return complete


class Simulation:
    """Which database is in use, and the thread that feeds the simulation one.

    Hold write_lock while writing to database(), and reading() while reading it.
    """

    def __init__(self, main_database: Path) -> None:
        path = main_database.with_name(DB_NAME)
        # Starting deletes the simulation database, so it must not be the main one
        if main_database.name.casefold() == DB_NAME:
            raise ValueError(f"the main database must not be named {DB_NAME}")
        self._main = main_database
        self._path = path
        self.write_lock = threading.Lock()
        # Held briefly, so no file is deleted while a GET has it open
        self._files = threading.Lock()
        # Serialises start and stop
        self._control = threading.Lock()
        self._active = False
        # Report ids repeat between databases, so a write must name the one it saw.
        # Changed only with both write_lock and _files held.
        self.dataset = secrets.token_hex(16)
        self._sent = 0
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def database(self) -> Path:
        return self._path if self._active else self._main

    @property
    def reserved_ids(self) -> int:
        """Ids up to this number belong to the feed."""
        return TOTAL if self._active else 0

    @contextmanager
    def reading(self) -> Iterator[Path]:
        with self._files:
            yield self.database()

    def status(self) -> dict | None:
        if not self._active:
            return None
        thread = self._thread
        return {
            "running": thread is not None and thread.is_alive(),
            "sent": self._sent,
            "total": TOTAL,
        }

    def start(self, interval_seconds: float) -> None:
        """Recreate the simulation database and start feeding it, or restart."""
        with self._control:
            # Loaded first, so a missing file leaves everything as it was
            reports = load_labeled_reports(*_DATASETS)
            if len(reports) != TOTAL:
                raise ValueError("the datasets do not hold the expected reports")
            texts = [item.report.text for item in reports]
            model = _replay_model()
            self._halt()
            with self.write_lock, self._files:
                # First, so it changes even if recreating fails part way
                self.dataset = secrets.token_hex(16)
                self._recreate()
                self._active = True
                self._sent = 0
                self._stop = threading.Event()
                self._thread = threading.Thread(
                    target=self._feed,
                    args=(texts, model, interval_seconds, self._stop),
                    name="floodline-simulation",
                    daemon=True,
                )
                # Started here, so no GET sees the new dataset as not running
                self._thread.start()

    def stop(self) -> None:
        """Stop the feed and go back to the main database."""
        with self._control:
            self._halt()
            with self.write_lock, self._files:
                self.dataset = secrets.token_hex(16)
                self._active = False

    def _halt(self) -> None:
        # Never called with write_lock held: the feed may be waiting for it
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None

    def _recreate(self) -> None:
        if (
            self._path.exists()
            and self._main.exists()
            and self._path.samefile(self._main)
        ):
            raise ValueError("the simulation database is the main database")
        for suffix in _SUFFIXES:
            self._path.with_name(self._path.name + suffix).unlink(missing_ok=True)
        Store(self._path)

    def _feed(
        self,
        texts: list[str],
        model: ChatModel,
        interval_seconds: float,
        stop: threading.Event,
    ) -> None:
        for number, text in enumerate(texts, start=1):
            # The first is sent at once
            if number > 1 and stop.wait(interval_seconds):
                return
            with self.write_lock:
                if stop.is_set():
                    return
                self._send(f"R{number:03d}", text, model)

    def _send(self, report_id: str, text: str, model: ChatModel) -> None:
        try:
            report = Report(id=report_id, received_at=now(), text=text)
            try:
                with ReviewService(self._path, model, model) as service:
                    service.submit(report)
            finally:
                # A report that failed processing is stored and counts as sent
                if Store(self._path).get(report_id) is not None:
                    self._sent += 1
        except Exception as error:
            # Only the type: a message or traceback can hold report text
            _log.error("simulation report failed (%s)", type(error).__name__)
