"""The state of one report as it goes through the graph."""

from typing import NotRequired, TypedDict

from floodline.ai import IntakeResult
from floodline.priority import Priority
from floodline.schemas.report import Report


# LangGraph does not allow a key with the same name as a node, hence the suffixes
class TriageState(TypedDict):
    """Only report is given as input. The graph fills in the rest.

    priority_result is None for a report sent to manual review.
    """

    report: Report
    intake_result: NotRequired[IntakeResult]
    priority_result: NotRequired[Priority | None]
    raw_replies: NotRequired[list[str]]
