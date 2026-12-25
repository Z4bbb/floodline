"""The report list as the API returns it, worked out from stored records."""

from collections.abc import Mapping, Sequence

from floodline.api.records import (
    decided,
    effective,
    is_manual_review,
    is_unprocessed,
    original_urgency,
    queue,
    rejected_ids,
)
from floodline.matching import Barangay, load_barangays, load_centres
from floodline.schemas import Action
from floodline.storage import Record

_STATES = {
    Action.APPROVE: "approved",
    Action.EDIT: "edited",
    Action.REJECT: "rejected",
}


def report_items(records: Sequence[Record]) -> list[dict]:
    """Every report: the open queue first, then the decided, latest first."""
    barangays = {barangay.code: barangay for _, barangay in load_barangays()}
    centres = load_centres()
    rejected = rejected_ids(records)
    ordered = [*queue(records), *decided(records)]
    return [_item(record, barangays, centres, rejected) for record in ordered]


def _place(
    code: str | None,
    barangays: Mapping[str, Barangay],
    centres: Mapping[str, tuple[float, float]],
) -> dict | None:
    """The confirmed barangay with its centre, or None."""
    barangay = None if code is None else barangays.get(code)
    if barangay is None:
        return None
    latitude, longitude = centres.get(code, (None, None))
    return {**barangay.model_dump(), "lat": latitude, "lon": longitude}


def _processing(record: Record) -> str:
    if is_unprocessed(record):
        return "unprocessed"
    return "manual_review" if is_manual_review(record) else "ok"


def _duplicate_note(record: Record) -> str | None:
    """Why the duplicate check is incomplete. Fixed wording and ids only."""
    duplicate = record.duplicate_result
    if duplicate is None:
        return None
    notes = [duplicate.reason] if duplicate.reason else []
    if duplicate.unchecked:
        notes.append(f"not compared: {', '.join(duplicate.unchecked)}")
    return "; ".join(notes) or None


def _item(
    record: Record,
    barangays: Mapping[str, Barangay],
    centres: Mapping[str, tuple[float, float]],
    rejected: frozenset[str],
) -> dict:
    now = effective(record)
    intake = record.intake_result
    fields = None if intake is None else intake.fields
    location = record.location_result
    priority = record.priority
    duplicate = record.duplicate_result
    decision = record.decision
    return {
        "id": record.report.id,
        "received_at": record.report.received_at.isoformat(),
        "text": record.report.text,
        "state": "open" if decision is None else _STATES[decision.action],
        "processing": _processing(record),
        "urgency": now.urgency,
        "urgency_edited": now.urgency_edited,
        "original_urgency": original_urgency(record),
        "place_text": None if fields is None else fields.place_text,
        "barangay": _place(now.barangay_code, barangays, centres),
        "place_status": None if location is None else location.status,
        "candidates": []
        if location is None
        else [barangay.model_dump() for barangay in location.candidates],
        "need": None if fields is None else fields.need,
        "hazard": None if fields is None else fields.hazard,
        "people": None if fields is None else fields.people,
        "vulnerable": [] if fields is None else list(fields.vulnerable),
        "reasons": [] if priority is None else list(priority.reasons),
        "intake_attempts": None if intake is None else intake.attempts,
        "manual_reason": None if intake is None else intake.reason,
        "duplicate_of": now.duplicate_of,
        "duplicate_edited": now.duplicate_edited,
        "duplicate_rejected": now.duplicate_of in rejected,
        "duplicate_checked": None if duplicate is None else duplicate.checked,
        "duplicate_note": _duplicate_note(record),
        "decision": None if decision is None else decision.model_dump(mode="json"),
    }
