"""Wire the nodes into the graph.

intake -> locate -> duplicates -> priority, or manual_review when extraction failed.
With a checkpointer, both paths then pause at approval.
"""

from collections.abc import Sequence

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from floodline.ai import ChatModel, IntakeStatus
from floodline.graph.nodes import (
    approval_node,
    duplicates_node,
    intake_node,
    locate_node,
    manual_review_node,
    priority_node,
)
from floodline.graph.state import TriageState
from floodline.matching import HistoryEntry


def _after_intake(state: TriageState) -> IntakeStatus:
    return state["intake_result"].status


def build_graph(
    model: ChatModel,
    compare_model: ChatModel | None = None,
    history: Sequence[HistoryEntry] = (),
    checkpointer: BaseCheckpointSaver | None = None,
) -> CompiledStateGraph:
    """Build the graph that calls model. Building it makes no model call.

    compare_model checks for duplicates among the earlier reports in history.
    Without it, shortlisted candidates are left unchecked.

    Run it with build_graph(model).invoke({"report": report}).

    With a checkpointer the graph also has the approval node, which interrupts for
    the coordinator's decision. Such a graph needs a thread_id to run.
    """
    builder = StateGraph(TriageState)
    builder.add_node("intake", intake_node(model))
    builder.add_node("locate", locate_node)
    builder.add_node("duplicates", duplicates_node(compare_model, history))
    builder.add_node("priority", priority_node)
    builder.add_node("manual_review", manual_review_node)

    builder.add_edge(START, "intake")
    builder.add_conditional_edges(
        "intake",
        _after_intake,
        {
            IntakeStatus.EXTRACTED: "locate",
            IntakeStatus.MANUAL_REVIEW: "manual_review",
        },
    )
    builder.add_edge("locate", "duplicates")
    builder.add_edge("duplicates", "priority")
    last = END
    if checkpointer is not None:
        builder.add_node("approval", approval_node)
        builder.add_edge("approval", END)
        last = "approval"
    builder.add_edge("priority", last)
    builder.add_edge("manual_review", last)
    return builder.compile(checkpointer=checkpointer)
