"""Submit, retry and decide, with every failure turned into a message.

Messages never hold report text. An unexpected error is named by its type only.
"""

import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError

from floodline.ai.client import ChatModel
from floodline.graph.review import DEFAULT_DB_PATH, ReviewService
from floodline.schemas import Action, Decision, Report, Urgency
from floodline.storage import AlreadyDecidedError, Record, ReportExistsError, Store
from floodline.ui import model_factory

DB_VAR = "FLOODLINE_DB"
_PHILIPPINE_TIME = timezone(timedelta(hours=8))
_ID_ATTEMPTS = 5


@dataclass(frozen=True)
class Outcome:
    """What to tell the coordinator. level is "success", "warning" or "error"."""

    level: str
    message: str
    detail: str | None = None
    # For submit: the report is now stored
    saved: bool = False
    report_id: str | None = None


def db_path() -> str:
    return os.environ.get(DB_VAR) or str(DEFAULT_DB_PATH)


def load_records() -> list[Record]:
    return Store(db_path()).records()


def _now() -> datetime:
    return datetime.now(_PHILIPPINE_TIME)


def _model() -> tuple[ChatModel | None, str | None]:
    """Return (model, None), or (None, the type of the error)."""
    try:
        return model_factory.make_model(), None
    except Exception as error:
        return None, type(error).__name__


def next_report_id(records: Sequence[Record]) -> str:
    """One past the highest id, or the first gap when the numbers run out."""
    used = {int(record.report.id[1:]) for record in records}
    number = max(used, default=0) + 1
    if number > 999:
        number = next((n for n in range(1, 1000) if n not in used), None)
        if number is None:
            raise ValueError("every report id is in use")
    return f"R{number:03d}"


def submit_report(text: str) -> Outcome:
    """Store a new report and process it. It stays pending if processing fails."""
    if not text.strip():
        return Outcome("error", "Enter the report text first.")
    path = db_path()
    model, problem = _model()
    try:
        for _ in range(_ID_ATTEMPTS):
            report = Report(
                id=next_report_id(load_records()), received_at=_now(), text=text
            )
            try:
                if model is None:
                    Store(path).claim(report)
                    return Outcome(
                        "warning",
                        f"{report.id} is queued but NOT PROCESSED: the model is not "
                        "available. Retry it from the queue.",
                        detail=problem,
                        saved=True,
                        report_id=report.id,
                    )
                return _process(path, report, model)
            except ReportExistsError:
                continue
        return Outcome("error", "No free report id was found. Try again.")
    except Exception as error:
        return Outcome(
            "error", "The report was not saved.", detail=type(error).__name__
        )


def _process(path: str, report: Report, model: ChatModel) -> Outcome:
    try:
        with ReviewService(path, model, model) as service:
            record = service.submit(report)
    except ReportExistsError:
        raise
    except Exception as error:
        if Store(path).get(report.id) is None:
            raise
        return Outcome(
            "warning",
            f"Processing failed. {report.id} stays pending and is NOT PROCESSED. "
            "Retry it from the queue.",
            detail=type(error).__name__,
            saved=True,
            report_id=report.id,
        )
    return _processed(record)


def _processed(record: Record) -> Outcome:
    report_id = record.report.id
    if record.priority is None:
        return Outcome(
            "warning",
            f"{report_id} is pending in MANUAL REVIEW. It has no urgency.",
            detail=record.intake_result and record.intake_result.reason,
            saved=True,
            report_id=report_id,
        )
    return Outcome(
        "success",
        f"{report_id} is in the queue for your decision.",
        saved=True,
        report_id=report_id,
    )


def _already_decided(report_id: str) -> Outcome:
    return Outcome("error", f"{report_id} was already decided. Nothing was changed.")


def retry_report(report_id: str) -> Outcome:
    """Process an unprocessed report again. This never decides anything."""
    model, problem = _model()
    try:
        with ReviewService(db_path(), model, model) as service:
            record = service.retry(report_id)
    except AlreadyDecidedError:
        return _already_decided(report_id)
    except Exception as error:
        if model is None and isinstance(error, ValueError):
            detail = problem
        else:
            detail = type(error).__name__
        # The storage errors are fixed wording with ids only
        if type(error).__module__.startswith("floodline."):
            detail = str(error)
        return Outcome(
            "error", f"Retry failed. {report_id} was not changed.", detail=detail
        )
    return _processed(record)


def decide_report(
    report_id: str,
    action: Action,
    *,
    urgency: Urgency | None = None,
    barangay_code: str | None = None,
    duplicate_of: str | None = None,
    clear_duplicate: bool = False,
    reason: str | None = None,
) -> Outcome:
    """Record the coordinator's decision. The service checks the rules."""
    failed = f"The decision for {report_id} was not saved."
    try:
        decision = Decision(
            action=action,
            decided_at=_now(),
            urgency=urgency,
            barangay_code=barangay_code,
            duplicate_of=duplicate_of,
            clear_duplicate=clear_duplicate,
            reason=(reason or "").strip() or None,
        )
        with ReviewService(db_path()) as service:
            service.decide(report_id, decision)
    except ValidationError as error:
        problems = error.errors(include_url=False, include_input=False)
        detail = "; ".join(p["msg"].removeprefix("Value error, ") for p in problems)
        return Outcome("error", failed, detail=detail)
    except AlreadyDecidedError:
        return _already_decided(report_id)
    except ValueError as error:
        return Outcome("error", failed, detail=str(error))
    except Exception as error:
        return Outcome("error", failed, detail=type(error).__name__)
    return Outcome("success", f"Decision saved for {report_id}.", saved=True)
