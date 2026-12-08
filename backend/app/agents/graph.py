"""LangGraph workflow with optional PostgreSQL checkpointing and observability."""
from __future__ import annotations

from app.agents.nodes import (
    draft_patch,
    plan_task,
    retrieve_context,
    review_patch,
    revise_patch,
    validate_generated_patch,
)
from app.agents.state import CodingState
from app.core.config import settings
from app.observability import build_callbacks, flush_callbacks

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


def _build_graph(checkpointer=None):
    from langgraph.graph import END, START, StateGraph

    builder = StateGraph(CodingState)
    builder.add_node("retrieve", retrieve_context)
    builder.add_node("plan", plan_task)
    builder.add_node("draft", draft_patch)
    builder.add_node("validate", validate_generated_patch)
    builder.add_node("review", review_patch)
    builder.add_node("revise", revise_patch)
    builder.add_edge(START, "retrieve")
    builder.add_conditional_edges("retrieve", _after_retrieval, {"plan": "plan", "end": END})
    builder.add_conditional_edges("plan", _after_plan, {"draft": "draft", "end": END})
    builder.add_conditional_edges("draft", _after_draft, {"validate": "validate", "revise": "revise", "end": END})
    builder.add_conditional_edges("validate", _after_validation, {"review": "review", "revise": "revise", "end": END})
    builder.add_conditional_edges("review", _after_review, {"revise": "revise", "end": END})
    builder.add_edge("revise", "validate")
    return builder.compile(checkpointer=checkpointer)


try:
    coding_graph = _build_graph()
except ImportError:
    coding_graph = None


def _checkpoint_connection_string() -> str:
    return settings.database_url.replace("postgresql+psycopg://", "postgresql://", 1)


def _initial_state(task: str, repository_id: str, clone_url: str, branch: str,
                   indexed_commit_sha: str, task_id: str,
                   repair_feedback: str = "") -> CodingState:
    return {
        "task_id": task_id,
        "repository_id": repository_id,
        "clone_url": clone_url,
        "branch": branch,
        "indexed_commit_sha": indexed_commit_sha,
        "task": task,
        "repair_feedback": repair_feedback,
        "revision_count": 0,
        "max_revisions": MAX_REVISIONS,
        "errors": [],
    }


def _format_result(result: dict, usage: dict) -> dict:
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
        "usage_metrics": usage,
    }


def _invoke_graph(initial: CodingState, task_id: str, resume: bool = False) -> tuple[dict, dict]:
    callbacks, usage = build_callbacks()
    config = {
        "recursion_limit": 20,
        "configurable": {"thread_id": task_id},
        "callbacks": callbacks,
    }
    try:
        if settings.langgraph_checkpointing_enabled:
            try:
                from langgraph.checkpoint.postgres import PostgresSaver
            except ImportError as exc:
                raise RuntimeError(
                    "Durable LangGraph checkpoints require langgraph-checkpoint-postgres"
                ) from exc
            with PostgresSaver.from_conn_string(_checkpoint_connection_string()) as checkpointer:
                checkpointer.setup()
                graph = _build_graph(checkpointer=checkpointer)
                if resume:
                    snapshot = graph.get_state(config)
                    if snapshot and snapshot.next:
                        result = graph.invoke(None, config=config)
                    elif snapshot:
                        result = snapshot.values
                    else:
                        raise RuntimeError("No checkpoint exists for this task")
                else:
                    result = graph.invoke(initial, config=config)
        else:
            if coding_graph is None:
                raise RuntimeError("LangGraph is not installed")
            if resume:
                raise RuntimeError("Resume requires LANGGRAPH_CHECKPOINTING_ENABLED=true")
            result = coding_graph.invoke(initial, config=config)
        return result, usage.as_dict()
    finally:
        flush_callbacks(callbacks)


def run_task_graph(
    task: str,
    repository_id: str,
    clone_url: str,
    branch: str,
    indexed_commit_sha: str,
    task_id: str = "",
    repair_feedback: str = "",
) -> dict:
    if not task_id:
        from uuid import uuid4
        task_id = str(uuid4())
    try:
        initial = _initial_state(task, repository_id, clone_url, branch, indexed_commit_sha, task_id, repair_feedback)
        result, usage = _invoke_graph(initial, task_id)
        return _format_result(result, usage)
    except Exception as exc:
        return {
            "plan": {},
            "diff": "",
            "review": {},
            "review_approved": False,
            "errors": [f"Coding workflow failed: {str(exc)[:1500]}"],
            "changes": [],
            "revision_count": 0,
            "usage_metrics": {},
        }


def resume_task_graph(task_id: str) -> dict:
    try:
        result, usage = _invoke_graph({}, task_id, resume=True)
        return _format_result(result, usage)
    except Exception as exc:
        return {
            "plan": {},
            "diff": "",
            "review": {},
            "review_approved": False,
            "errors": [f"Workflow resume failed: {str(exc)[:1500]}"],
            "changes": [],
            "revision_count": 0,
            "usage_metrics": {},
        }
