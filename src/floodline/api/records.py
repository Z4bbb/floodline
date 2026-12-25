"""The values in force and the queue order, worked out from stored records."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from floodline.ai import IntakeStatus
from floodline.matching import LocationStatus
from floodline.schemas import Action, Urgency
from floodline.storage import Record

# Highest first
URGENCY_ORDER = (Urgency.CRITICAL, Urgency.HIGH, Urgency.MEDIUM, Urgency.LOW)


@dataclass(frozen=True)
class Effective:
    """The values in force: the coordinator's edit where there is one."""

    urgency: Urgency | None
    urgency_edited: bool
    # None when the place is not confirmed
    barangay_code: str | None
    barangay_edited: bool
    duplicate_of: str | None
    duplicate_edited: bool


def original_urgency(record: Record) -> Urgency | None:
    return None if record.priority is None else record.priority.level


def original_barangay_code(record: Record) -> str | None:
    """The matched barangay, or None if the match needs confirmation."""
    location = record.location_result
    if location is None or location.status != LocationStatus.MATCHED:
        return None
    return location.candidates[0].code


def original_duplicate_of(record: Record) -> str | None:
    duplicate = record.duplicate_result
    return None if duplicate is None else duplicate.duplicate_of


def effective(record: Record) -> Effective:
    decision = record.decision
    urgency = original_urgency(record)
    code = original_barangay_code(record)
    link = original_duplicate_of(record)
    urgency_edited = barangay_edited = duplicate_edited = False
    if decision is not None:
        if decision.urgency is not None:
            urgency, urgency_edited = decision.urgency, True
        if decision.barangay_code is not None:
            code, barangay_edited = decision.barangay_code, True
        if decision.clear_duplicate:
            link, duplicate_edited = None, True
        elif decision.duplicate_of is not None:
            link, duplicate_edited = decision.duplicate_of, True
    return Effective(
        urgency, urgency_edited, code, barangay_edited, link, duplicate_edited
    )


def is_unprocessed(record: Record) -> bool:
    return record.intake_result is None


def is_manual_review(record: Record) -> bool:
    intake = record.intake_result
    return intake is not None and intake.status == IntakeStatus.MANUAL_REVIEW


def queue(records: Iterable[Record]) -> list[Record]:
    """Undecided reports: those without a priority first, then by urgency.

    Within a group, the oldest received comes first.
    """

    def key(record: Record) -> tuple:
        level = original_urgency(record)
        rank = 0 if level is None else 1 + URGENCY_ORDER.index(level)
        return rank, record.report.received_at, record.report.id

    return sorted((r for r in records if r.decision is None), key=key)


def decided(records: Iterable[Record]) -> list[Record]:
    """Decided reports, the latest decision first."""
    return sorted(
        (r for r in records if r.decision is not None),
        key=lambda r: (r.decision.decided_at, r.report.id),
        reverse=True,
    )


def rejected_ids(records: Iterable[Record]) -> frozenset[str]:
    return frozenset(
        r.report.id
        for r in records
        if r.decision is not None and r.decision.action == Action.REJECT
    )


def next_report_id(records: Sequence[Record]) -> str:
    """One past the highest id, or the first gap when the numbers run out."""
    used = {int(record.report.id[1:]) for record in records}
    number = max(used, default=0) + 1
    if number > 999:
        number = next((n for n in range(1, 1000) if n not in used), None)
        if number is None:
            raise ValueError("every report id is in use")
    return f"R{number:03d}"
