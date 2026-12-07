from app.agents.nodes import draft_patch, plan_task, retrieve_context, review_patch
from app.agents.state import CodingState

try:
    from langgraph.graph import END, START, StateGraph

    graph_builder = StateGraph(CodingState)
    graph_builder.add_node("plan", plan_task)
    graph_builder.add_node("retrieve", retrieve_context)
    graph_builder.add_node("draft", draft_patch)
    graph_builder.add_node("review", review_patch)
    graph_builder.add_edge(START, "plan")
    graph_builder.add_edge("plan", "retrieve")
    graph_builder.add_edge("retrieve", "draft")
    graph_builder.add_edge("draft", "review")
    graph_builder.add_edge("review", END)
    coding_graph = graph_builder.compile()
except ImportError:  # Enables lightweight unit tests without optional graph dependencies.
    coding_graph = None


def run_task_graph(task: str) -> dict:
    initial: CodingState = {"task": task}
    if coding_graph is None:
        result = {**initial, **plan_task(initial), **retrieve_context(initial)}
        result.update(draft_patch(result))
        result.update(review_patch(result))
    else:
        result = coding_graph.invoke(initial)
    return {
        "plan": result.get("plan", []),
        "diff": result.get("diff", ""),
        "review": result.get("review", ""),
        "errors": result.get("errors", []),
    }
