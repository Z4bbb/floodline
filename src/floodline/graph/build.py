"""Wire the nodes into the graph.

intake -> priority, or manual_review when extraction failed.
"""

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from floodline.ai import ChatModel, IntakeStatus
from floodline.graph.nodes import intake_node, manual_review_node, priority_node
from floodline.graph.state import TriageState


def _after_intake(state: TriageState) -> IntakeStatus:
    return state["intake_result"].status


def build_graph(model: ChatModel) -> CompiledStateGraph:
    """Build the graph that calls model. Building it makes no model call.

    Run it with build_graph(model).invoke({"report": report}).
    """
    builder = StateGraph(TriageState)
    builder.add_node("intake", intake_node(model))
    builder.add_node("priority", priority_node)
    builder.add_node("manual_review", manual_review_node)

    builder.add_edge(START, "intake")
    builder.add_conditional_edges(
        "intake",
        _after_intake,
        {
            IntakeStatus.EXTRACTED: "priority",
            IntakeStatus.MANUAL_REVIEW: "manual_review",
        },
    )
    builder.add_edge("priority", END)
    builder.add_edge("manual_review", END)
    return builder.compile()
