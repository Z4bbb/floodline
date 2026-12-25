"""Submit, retry and decide on a given database, with every failure as a result.

Messages are fixed wording with checked report ids only, never report text or the
text of an unexpected error. The caller holds the write lock.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import ValidationError

from floodline.ai.client import ChatModel
from floodline.api.bodies import DecisionBody
from floodline.api.records import next_report_id
from floodline.graph.review import ReviewService
from floodline.schemas import Decision, Report
from floodline.storage import (
    AlreadyDecidedError,
    Record,
    ReportExistsError,
    ResultsExistError,
    Store,
    UnknownReportError,
)

_log = logging.getLogger(__name__)

ModelFactory = Callable[[], ChatModel]

_PHILIPPINE_TIME = timezone(timedelta(hours=8))
_REPORT_ID = re.compile(r"R[0-9]{3}")


@dataclass(frozen=True)
class Result:
    """What to tell the caller. level is "success", "warning" or "error"."""

    status: int
    level: str
    message: str
    # The stored report to send back, if any
    report_id: str | None = None


def now() -> datetime:
    return datetime.now(_PHILIPPINE_TIME)


def _log_failure(what: str, error: Exception) -> None:
    # Only the type: a message or traceback can hold report text
    _log.error("%s failed (%s)", what, type(error).__name__)


def _make_model(factory: ModelFactory) -> ChatModel | None:
    try:
        return factory()
    except Exception as error:
        _log_failure("building the model", error)
        return None


def _processed(record: Record) -> Result:
    report_id = record.report.id
    if record.priority is None:
        return Result(
            200,
            "warning",
            f"{report_id} is pending in MANUAL REVIEW. It has no urgency.",
            report_id,
        )
    return Result(
        200, "success", f"{report_id} is in the queue for your decision.", report_id
    )


def _unknown() -> Result:
    return Result(404, "error", "There is no report with this id.")


def _already_decided(report_id: str) -> Result:
    return Result(
        409,
        "error",
        f"{report_id} was already decided. Nothing was changed.",
        report_id,
    )


def _free_id(records: list[Record], reserved: int) -> str:
    """The next id. Ids up to reserved are left for the simulation feed."""
    if not reserved:
        return next_report_id(records)
    used = (int(record.report.id[1:]) for record in records)
    number = max(reserved, max(used, default=0)) + 1
    if number > 999:
        raise ValueError("every report id is in use")
    return f"R{number:03d}"


def submit(path: Path, text: str, factory: ModelFactory, reserved: int) -> Result:
    """Store a new report and process it. It stays pending if processing fails."""
    report_id = None
    try:
        model = _make_model(factory)
        store = Store(path)
        report = Report(
            id=_free_id(store.records(), reserved), received_at=now(), text=text
        )
        if model is None:
            store.claim(report)
            return Result(
                200,
                "warning",
                f"{report.id} is queued but NOT PROCESSED: the model is not "
                "available. Retry it from the queue.",
                report.id,
            )
        report_id = report.id
        with ReviewService(path, model, model) as service:
            record = service.submit(report)
        return _processed(record)
    except ReportExistsError:
        # Only another program writing to the same database can cause this
        return Result(409, "error", "That report id already exists. Try again.")
    except Exception as error:
        _log_failure("submit", error)
        if report_id is not None and _is_stored(path, report_id):
            return Result(
                200,
                "warning",
                f"Processing failed. {report_id} stays pending and is NOT PROCESSED. "
                "Retry it from the queue.",
                report_id,
            )
        return Result(500, "error", "The report was not saved.")


def _is_stored(path: Path, report_id: str) -> bool:
    try:
        return Store(path).get(report_id) is not None
    except Exception as error:
        _log_failure("reading a report", error)
        return False


def _find(path: Path, report_id: str) -> Record | None:
    if not _REPORT_ID.fullmatch(report_id) or not path.is_file():
        return None
    return Store(path).get(report_id)


def retry(path: Path, report_id: str, factory: ModelFactory) -> Result:
    """Process an unprocessed report again. This never decides anything."""
    try:
        record = _find(path, report_id)
        if record is None:
            return _unknown()
        if record.decision is not None:
            return _already_decided(report_id)
        has_results = Result(
            409,
            "error",
            f"{report_id} already has results. Nothing was changed.",
            report_id,
        )
        if record.intake_result is not None:
            return has_results
        model = _make_model(factory)
        try:
            with ReviewService(path, model, model) as service:
                record = service.retry(report_id)
        except ResultsExistError:
            return has_results
        except ValueError:
            if model is not None:
                raise
            return Result(
                503,
                "error",
                f"Retry failed: the model is not available. {report_id} was not "
                "changed.",
                report_id,
            )
        return _processed(record)
    except Exception as error:
        _log_failure("retry", error)
        return Result(500, "error", "Retry failed. The report was not changed.")


def decide(path: Path, report_id: str, body: DecisionBody) -> Result:
    """Record the coordinator's decision. The store checks the rules."""
    failed = "The decision was not saved."
    try:
        if _find(path, report_id) is None:
            return _unknown()
        try:
            decision = Decision(
                action=body.action,
                decided_at=now(),
                urgency=body.urgency,
                barangay_code=body.barangay_code,
                duplicate_of=body.duplicate_of,
                clear_duplicate=body.clear_duplicate,
                reason=(body.reason or "").strip() or None,
            )
        except ValidationError as error:
            # The schema's own wording, without the input
            problems = error.errors(include_url=False, include_input=False)
            detail = "; ".join(
                p["msg"].removeprefix("Value error, ") for p in problems
            )
            return Result(422, "error", f"{failed} {detail}.", report_id)
        try:
            with ReviewService(path) as service:
                service.decide(report_id, decision)
        except AlreadyDecidedError:
            return _already_decided(report_id)
        except UnknownReportError:
            return _unknown()
        except ValidationError:
            # A stored record that cannot be read, not a bad request
            raise
        except ValueError as error:
            # check_decision's messages are fixed wording
            return Result(422, "error", f"{failed} {error}.", report_id)
        return Result(200, "success", f"Decision saved for {report_id}.", report_id)
    except Exception as error:
        _log_failure("decision", error)
        return Result(500, "error", failed)
