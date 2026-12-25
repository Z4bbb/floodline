"""The state of one report as it goes through the graph."""

from typing import NotRequired, TypedDict

from floodline.ai import DuplicateResult, IntakeResult
from floodline.matching import LocationResult
from floodline.priority import Priority
from floodline.schemas.decision import Decision
from floodline.schemas.report import Report


# LangGraph does not allow a key with the same name as a node, hence the suffixes
class TriageState(TypedDict):
    """Only report is given as input. The graph fills in the rest.

    priority_result is None for a report sent to manual review, which also has no
    location_result or duplicate_result. decision is set only when the graph has a
    checkpointer and the coordinator has decided.
    """

    report: Report
    intake_result: NotRequired[IntakeResult]
    location_result: NotRequired[LocationResult]
    duplicate_result: NotRequired[DuplicateResult]
    priority_result: NotRequired[Priority | None]
    raw_replies: NotRequired[list[str]]
    decision: NotRequired[Decision]
