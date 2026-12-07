"""LangGraph workflow: retrieve → plan → draft → validate → review → bounded revision."""
from app.agents.nodes import (
    draft_patch,
    plan_task,
    retrieve_context,
    review_patch,
    revise_patch,
    validate_generated_patch,
)
from app.agents.state import CodingState

MAX_REVISIONS = 2


def _after_retrieval(state: CodingState) -> str:
    return "end" if state.get("errors") else "plan"


def _after_plan(state: CodingState) -> str:
    return "end" if state.get("errors") else "draft"


def _after_draft(state: CodingState) -> str:
    if not state.get("errors"):
        return "validate"
    if state.get("revision_count", 0) < state.get("max_revisions", MAX_REVISIONS):
        return "revise"
    return "end"


def _after_validation(state: CodingState) -> str:
    if not state.get("errors"):
        return "review"
    if state.get("revision_count", 0) < state.get("max_revisions", MAX_REVISIONS):
        return "revise"
    return "end"


def _after_review(state: CodingState) -> str:
    if state.get("errors") or state.get("review_approved"):
        return "end"
    if state.get("revision_count", 0) < state.get("max_revisions", MAX_REVISIONS):
        return "revise"
    return "end"


try:
    from langgraph.graph import END, START, StateGraph

    builder = StateGraph(CodingState)
    builder.add_node("retrieve", retrieve_context)
    builder.add_node("plan", plan_task)
    builder.add_node("draft", draft_patch)
    builder.add_node("validate", validate_generated_patch)
    builder.add_node("review", review_patch)
    builder.add_node("revise", revise_patch)

    builder.add_edge(START, "retrieve")
    builder.add_conditional_edges("retrieve", _after_retrieval, {
        "plan": "plan",
        "end": END,
    })
    builder.add_conditional_edges("plan", _after_plan, {
        "draft": "draft",
        "end": END,
    })
    builder.add_conditional_edges("draft", _after_draft, {
        "validate": "validate",
        "end": END,
    })
    builder.add_conditional_edges("validate", _after_validation, {
        "review": "review",
        "revise": "revise",
        "end": END,
    })
    builder.add_conditional_edges("review", _after_review, {
        "revise": "revise",
        "end": END,
    })
    builder.add_edge("revise", "validate")

    coding_graph = builder.compile()
except ImportError:
    coding_graph = None


def run_task_graph(
    task: str,
    repository_id: str,
    clone_url: str,
    branch: str,
    indexed_commit_sha: str,
    task_id: str = "",
) -> dict:
    if coding_graph is None:
        return {
            "plan": {},
            "diff": "",
            "review": {},
            "review_approved": False,
            "errors": ["LangGraph is not installed; install backend project dependencies."],
            "changes": [],
            "revision_count": 0,
        }

    initial: CodingState = {
        "task_id": task_id,
        "repository_id": repository_id,
        "clone_url": clone_url,
        "branch": branch,
        "indexed_commit_sha": indexed_commit_sha,
        "task": task,
        "revision_count": 0,
        "max_revisions": MAX_REVISIONS,
        "errors": [],
    }
    try:
        result = coding_graph.invoke(initial, config={"recursion_limit": 20})
    except Exception as exc:
        return {
            "plan": {},
            "diff": "",
            "review": {},
            "review_approved": False,
            "errors": [f"Coding workflow failed: {str(exc)[:1500]}"],
            "changes": [],
            "revision_count": 0,
        }

    changes = result.get("changes", {})
    explanations = result.get("change_explanations", {})
    patch_files = [
        {"path": path, "content": content, "explanation": explanations.get(path, "")}
        for path, content in changes.items()
    ]
    return {
        "plan": result.get("plan", {}),
        "diff": result.get("diff", ""),
        "review": result.get("review", {}),
        "review_approved": bool(result.get("review_approved")),
        "errors": result.get("errors", []),
        "changes": patch_files,
        "retrieved_paths": result.get("retrieved_paths", []),
        "revision_count": result.get("revision_count", 0),
    }
