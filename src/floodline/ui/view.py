"""What the dashboard shows, worked out from stored records. No Streamlit here."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from floodline.ai import IntakeStatus
from floodline.matching import Barangay, LocationStatus
from floodline.schemas import Action, Urgency
from floodline.storage import Record

# Highest first
URGENCY_ORDER = (Urgency.CRITICAL, Urgency.HIGH, Urgency.MEDIUM, Urgency.LOW)

ACTION_WORDS = {
    Action.APPROVE: "APPROVED",
    Action.EDIT: "EDITED",
    Action.REJECT: "REJECTED",
}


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


def urgency_word(urgency: Urgency | None) -> str:
    return "NO URGENCY" if urgency is None else urgency.value.upper()


def rejected_ids(records: Iterable[Record]) -> frozenset[str]:
    return frozenset(
        r.report.id
        for r in records
        if r.decision is not None and r.decision.action == Action.REJECT
    )


def rejected_note(report_id: str | None, rejected: frozenset[str]) -> str:
    """Words to put next to a link to a rejected report, else nothing."""
    return f" ({report_id} was REJECTED)" if report_id in rejected else ""


def card_label(record: Record, rejected: frozenset[str] = frozenset()) -> str:
    """One line naming a report. Built only from ids and fixed words."""
    now = effective(record)
    parts = [record.report.id]
    if record.decision is not None:
        parts.append(ACTION_WORDS[record.decision.action])
    if is_unprocessed(record):
        parts.append("NOT PROCESSED")
    elif is_manual_review(record):
        parts.append("MANUAL REVIEW")
    parts.append(urgency_word(now.urgency))
    duplicate = record.duplicate_result
    if now.duplicate_of is not None:
        prefix = "DUPLICATE" if now.duplicate_edited else "POSSIBLE DUPLICATE"
        note = rejected_note(now.duplicate_of, rejected)
        parts.append(f"{prefix} of {now.duplicate_of}{note}")
    elif not now.duplicate_edited and duplicate is not None and not duplicate.checked:
        parts.append("DUPLICATE CHECK INCOMPLETE")
    if now.barangay_code is None:
        parts.append("PLACE NOT CONFIRMED")
    return " | ".join(parts)


@dataclass(frozen=True)
class MapPoint:
    """The reports placed in one barangay, shown at its centre."""

    barangay: Barangay
    latitude: float
    longitude: float
    count: int
    # None when none of the reports has an urgency
    highest: Urgency | None
    without_urgency: int


def map_data(
    records: Sequence[Record],
    barangays: Mapping[str, Barangay],
    centres: Mapping[str, tuple[float, float]],
) -> tuple[list[MapPoint], list[Record]]:
    """Return one point per barangay, and the reports that cannot be placed.

    Rejected reports are in neither.
    """
    placed: dict[str, list[Urgency | None]] = {}
    unplaced = []
    for record in records:
        decision = record.decision
        if decision is not None and decision.action == Action.REJECT:
            continue
        now = effective(record)
        if now.barangay_code in barangays and now.barangay_code in centres:
            placed.setdefault(now.barangay_code, []).append(now.urgency)
        else:
            unplaced.append(record)

    points = []
    for code, levels in placed.items():
        known = [level for level in levels if level is not None]
        latitude, longitude = centres[code]
        points.append(
            MapPoint(
                barangay=barangays[code],
                latitude=latitude,
                longitude=longitude,
                count=len(levels),
                highest=min(known, key=URGENCY_ORDER.index) if known else None,
                without_urgency=len(levels) - len(known),
            )
        )
    points.sort(key=lambda point: (point.barangay.city, point.barangay.name))
    return points, unplaced


def point_summary(point: MapPoint) -> str:
    """Plain text for one map point: names from the list, counts and levels only."""
    highest = "none set" if point.highest is None else urgency_word(point.highest)
    text = (
        f"{point.barangay.name}, {point.barangay.city}: {point.count} report(s). "
        f"Highest urgency: {highest}."
    )
    if point.without_urgency:
        text += f" Without urgency: {point.without_urgency}."
    return text
