"""Shortlist earlier reports that may describe the same event.

This only suggests. Nothing is deleted, merged or changed.
"""

from collections.abc import Iterable
from datetime import timedelta

from pydantic import BaseModel, ConfigDict

from floodline.matching.location import LocationResult, LocationStatus
from floodline.schemas.report import Report

_WINDOW = timedelta(hours=6)
_LIMIT = 5


class HistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    report: Report
    location: LocationResult
    duplicate_of: str | None = None


class Shortlist(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    candidates: list[HistoryEntry]
    complete: bool
    reason: str | None = None


def shortlist(
    report: Report, location: LocationResult, history: Iterable[HistoryEntry]
) -> Shortlist:
    """List up to 5 recent reports from the same barangay, oldest first.

    complete is False, with a reason, when some reports could not be compared.
    """
    if location.status != LocationStatus.MATCHED:
        return Shortlist(
            candidates=[], complete=False, reason="location not confirmed"
        )
    code = location.candidates[0].code
    near = [
        entry
        for entry in history
        if entry.report.id != report.id
        and entry.location.status == LocationStatus.MATCHED
        and entry.location.candidates[0].code == code
        and timedelta(0) <= report.received_at - entry.report.received_at <= _WINDOW
    ]
    near.sort(key=lambda entry: entry.report.received_at)
    complete = len(near) <= _LIMIT
    return Shortlist(
        candidates=near[-_LIMIT:],
        complete=complete,
        reason=None if complete else "older reports not compared",
    )
