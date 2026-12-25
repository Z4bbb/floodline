"""Submit reports for review and record the coordinator's decisions.

The graph's checkpoints and the Store share one SQLite file. The Store is the source
of truth and is what the queue reads. A checkpoint only holds a paused graph.

LangSmith tracing is turned off for every graph run made here, because the state
holds report text.
"""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from os import PathLike
from pathlib import Path
from typing import Self

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from langsmith import tracing_context

from floodline.ai import (
    ChatModel,
    DuplicateResult,
    IntakeResult,
    IntakeStatus,
    Message,
)
from floodline.graph.build import build_graph
from floodline.matching import Barangay, HistoryEntry, LocationResult, LocationStatus
from floodline.priority import Priority
from floodline.schemas import (
    Action,
    Decision,
    ExtractedFields,
    Hazard,
    Need,
    Report,
    Urgency,
    VulnerableGroup,
)
from floodline.storage import (
    AlreadyDecidedError,
    Record,
    ResultsExistError,
    Store,
    UnknownReportError,
)

DEFAULT_DB_PATH = Path(__file__).resolve().parents[3] / "floodline.db"

# Every project type that goes into the state, including nested ones. A type that
# is missing here is read back from a checkpoint as plain data.
_STATE_TYPES = (
    Report,
    IntakeResult,
    IntakeStatus,
    ExtractedFields,
    Hazard,
    Need,
    VulnerableGroup,
    LocationResult,
    LocationStatus,
    Barangay,
    DuplicateResult,
    Priority,
    Urgency,
    Decision,
    Action,
)


def _no_model(messages: list[Message]) -> str:
    raise RuntimeError("this ReviewService has no model")


@contextmanager
def _untraced() -> Iterator[None]:
    """Run a graph with tracing off, whatever the environment or .env says."""
    # With tracing off, langchain raises an error if either of these old ones is set
    for name in ("LANGCHAIN_TRACING", "LANGCHAIN_HANDLER"):
        os.environ.pop(name, None)
    with tracing_context(enabled=False):
        yield


class ReviewService:
    """The review workflow on one database file. Use it in a with block, or close it.

    model may be None when only pending and decide are used, or retry on a report
    whose graph had finished its results.
    """

    def __init__(
        self,
        db_path: str | PathLike[str] = DEFAULT_DB_PATH,
        model: ChatModel | None = None,
        compare_model: ChatModel | None = None,
    ) -> None:
        self._model = model
        self._compare_model = compare_model
        self._store = Store(db_path)
        # LangGraph may write checkpoints from another thread
        self._connection = sqlite3.connect(db_path, check_same_thread=False)
        self._saver = SqliteSaver(
            self._connection,
            serde=JsonPlusSerializer(allowed_msgpack_modules=_STATE_TYPES),
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self._connection.close()

    def _graph(self, history: list[HistoryEntry] | None = None) -> CompiledStateGraph:
        return build_graph(
            self._model or _no_model,
            self._compare_model,
            history or (),
            checkpointer=self._saver,
        )

    def submit(self, report: Report) -> Record:
        """Queue a new report, run it up to the approval pause and save its results.

        The report is queued first, so it stays pending if the run fails. Raises
        ReportExistsError, before any model call, if the id is stored.
        """
        if self._model is None:
            raise ValueError("submit needs a model")
        self._store.claim(report)
        graph = self._graph(self._store.history())
        with _untraced():
            state = graph.invoke({"report": report}, _config(report.id))
        return self._save(report.id, state)

    def retry(self, report_id: str) -> Record:
        """Get results for an undecided report that has none.

        Uses the checkpoint if the graph got as far as the results, else runs the
        graph again from the start, which needs a model. Raises UnknownReportError,
        AlreadyDecidedError or ResultsExistError.
        """
        record = self._store.get(report_id)
        if record is None:
            raise UnknownReportError("no report with this id")
        if record.decision is not None:
            raise AlreadyDecidedError("the report already has a decision")
        if record.intake_result is not None:
            raise ResultsExistError(f"report {report_id} already has results")

        graph = self._graph(self._store.history())
        config = _config(report_id)
        state = graph.get_state(config).values
        # Set last, by the priority or manual_review node
        if "priority_result" not in state:
            if self._model is None:
                raise ValueError("retry needs a model to run the graph again")
            self._saver.delete_thread(report_id)
            with _untraced():
                state = graph.invoke({"report": record.report}, config)
        return self._save(report_id, state)

    def _save(self, report_id: str, state: dict) -> Record:
        self._store.save_results(
            report_id,
            state.get("intake_result"),
            state.get("location_result"),
            state.get("duplicate_result"),
            state.get("priority_result"),
        )
        return self._store.get(report_id)

    def pending(self) -> list[Record]:
        """Reports waiting for a decision, oldest received first."""
        return self._store.pending()

    def decide(self, report_id: str, decision: Decision) -> Record:
        """Save the decision, resuming the report's graph if it is paused.

        Raises as Store.check_decision does, before the graph is resumed. The
        decision passed here is the one saved, even if an earlier call that failed
        had already given the graph another one. No model is called.
        """
        self._store.check_decision(report_id, decision)
        graph = self._graph()
        config = _config(report_id)
        # Resuming any other unfinished graph would run nodes that need a model
        if graph.get_state(config).next == ("approval",):
            with _untraced():
                graph.invoke(Command(resume=decision.model_dump(mode="json")), config)
        self._store.record_decision(report_id, decision)
        return self._store.get(report_id)


def _config(report_id: str) -> dict:
    return {"configurable": {"thread_id": report_id}}
