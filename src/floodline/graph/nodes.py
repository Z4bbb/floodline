"""The graph nodes. Each returns only the state keys it sets."""

from collections.abc import Callable

from floodline.ai import ChatModel, Message, run_intake
from floodline.graph.state import TriageState
from floodline.priority import prioritize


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


def priority_node(state: TriageState) -> dict:
    """Set the priority with the code rules."""
    return {"priority_result": prioritize(state["intake_result"].fields)}


def manual_review_node(state: TriageState) -> dict:
    """Leave the report unranked. intake_result already has its id and the reason."""
    return {"priority_result": None}
