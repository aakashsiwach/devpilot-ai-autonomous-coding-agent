from typing import Any, TypedDict


class CodingState(TypedDict, total=False):
    task_id: str
    repository_id: str
    clone_url: str
    branch: str
    indexed_commit_sha: str
    task: str
    repair_feedback: str
    plan: dict[str, Any]
    retrieved_context: list[dict[str, Any]]
    source_files: dict[str, str]
    retrieved_paths: list[str]
    changes: dict[str, str]
    change_explanations: dict[str, str]
    diff: str
    review: dict[str, Any]
    review_approved: bool
    revision_instructions: str
    revision_count: int
    max_revisions: int
    errors: list[str]
