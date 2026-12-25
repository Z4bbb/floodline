"""The graph nodes. Each returns only the state keys it sets."""

from collections.abc import Callable, Sequence
from dataclasses import replace

from langgraph.types import interrupt

from floodline.ai import ChatModel, Message, find_duplicate, run_intake
from floodline.graph.state import TriageState
from floodline.matching import HistoryEntry, locate, shortlist
from floodline.priority import prioritize
from floodline.schemas.decision import Decision


def intake_node(model: ChatModel) -> Callable[[TriageState], dict]:
    """Build the intake node around model, keeping its raw replies."""

    def intake(state: TriageState) -> dict:
        replies: list[str] = []

        def recording(messages: list[Message]) -> str:
            reply = model(messages)
            replies.append(reply)
            return reply

        result = run_intake(state["report"], recording)
        return {"intake_result": result, "raw_replies": replies}

    return intake


def locate_node(state: TriageState) -> dict:
    """Match the extracted place to a barangay."""
    return {"location_result": locate(state["intake_result"].fields.place_text)}


def duplicates_node(
    model: ChatModel | None, history: Sequence[HistoryEntry]
) -> Callable[[TriageState], dict]:
    """Build the node that flags a possible duplicate of a report in history."""

    def duplicates(state: TriageState) -> dict:
        report = state["report"]
        # A report already linked to this one would make it a duplicate of itself
        others = [entry for entry in history if entry.duplicate_of != report.id]
        shortlisted = shortlist(report, state["location_result"], others)
        result = find_duplicate(report.text, shortlisted.candidates, model)
        # Without a match, reports left out of the shortlist could still be one
        if not shortlisted.complete and result.duplicate_of is None:
            result = replace(result, checked=False, reason=shortlisted.reason)
        return {"duplicate_result": result}

    return duplicates


def priority_node(state: TriageState) -> dict:
    """Set the priority with the code rules."""
    return {"priority_result": prioritize(state["intake_result"].fields)}


def manual_review_node(state: TriageState) -> dict:
    """Leave the report unranked. intake_result already has its id and the reason."""
    return {"priority_result": None}


def approval_node(state: TriageState) -> dict:
    """Pause until the coordinator decides.

    This node runs again from its start on resume, so it must have no side effects.
    """
    value = interrupt(
        {
            "report_id": state["report"].id,
            "manual_review": state["priority_result"] is None,
        }
    )
    return {"decision": Decision.model_validate(value)}
