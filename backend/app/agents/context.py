"""Task-scoped source retrieval pinned to the repository index commit."""
from __future__ import annotations

from pathlib import Path

from app.core.config import settings
from app.integrations.github_source import GitHubRepositorySource, parse_github_url
from app.integrations.github_app import get_github_token
from app.rag.file_policy import should_index_path, SUPPORTED_SUFFIXES
from app.agents.patching import is_safe_source_path
from app.rag.search import search_repository


def load_task_context(
    repository_id: str,
    clone_url: str,
    branch: str,
    indexed_commit_sha: str,
    query: str,
) -> tuple[list[dict], dict[str, str]]:
    if not indexed_commit_sha:
        raise RuntimeError("Repository has no indexed commit; index it before creating a coding task")

    # Retrieve against the persisted index, then ensure raw source still matches that commit.
    chunks = search_repository(repository_id, query, limit=12)
    if not chunks:
        raise RuntimeError("Code retrieval returned no relevant chunks for this task")

    repository_name = parse_github_url(clone_url)
    source = GitHubRepositorySource(token=get_github_token(repository_name, access="read"))
    try:
        snapshot = source.get_snapshot(repository_name, branch)
        if snapshot.commit_sha != indexed_commit_sha:
            raise RuntimeError(
                "Repository HEAD differs from the indexed commit. Re-index the repository "
                "before running the coding agent."
            )

        files_by_path = {item.path: item for item in snapshot.files}
        ranked_paths: list[str] = []
        for chunk in chunks:
            path = chunk["path"]
            if path not in ranked_paths:
                ranked_paths.append(path)

        source_files: dict[str, str] = {}
        total_chars = 0
        patch_paths = [path for path in ranked_paths if is_safe_source_path(path)][:4]
        for path in patch_paths:
            item = files_by_path.get(path)
            if (
                item is None
                or Path(path).suffix.lower() not in SUPPORTED_SUFFIXES
                or not should_index_path(
                    item.path,
                    item.size,
                    max_file_bytes=settings.index_max_file_bytes,
                )
            ):
                continue
            raw = source.read_blob(
                repository_name,
                item.sha,
                max_bytes=settings.index_max_file_bytes,
            )
            text = raw.decode("utf-8")
            if chr(0) in text:
                continue
            # Only send complete files to the model. Never diff against truncated source.
            if len(text) > 18_000:
                continue
            remaining = 48_000 - total_chars
            if remaining <= 0 or len(text) > remaining:
                break
            source_files[path] = text
            total_chars += len(text)

        if not source_files:
            raise RuntimeError(
                "No complete, safe supported-language patch targets under 18 KB were retrieved"
            )

        selected = [
            {
                "path": chunk["path"],
                "language": chunk.get("language", ""),
                "symbol": chunk["symbol"],
                "start_line": chunk["start_line"],
                "end_line": chunk["end_line"],
                "score": chunk["score"],
                "retrieval_methods": chunk["retrieval_methods"],
                "content": chunk["content"][:6000],
            }
            for chunk in chunks
        ]
        return selected, source_files
    finally:
        source.close()
