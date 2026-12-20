"""Build a bounded, commit-pinned multi-language workspace for isolated tests."""
from __future__ import annotations

from pathlib import PurePosixPath

from app.agents.patching import build_unified_diff, is_safe_source_path, validate_patch
from app.integrations.github_source import GitHubRepositorySource, parse_github_url

IGNORED_PARTS = {
    ".git", ".github", ".venv", "venv", "node_modules", "vendor", "dist", "build",
    "__pycache__", ".mypy_cache", ".pytest_cache", ".tox", "coverage", "site-packages",
}
SENSITIVE_NAMES = {
    ".env", ".env.local", ".env.production", ".env.test", "id_rsa", "id_ed25519",
}
CONFIG_NAMES = {
    "pyproject.toml", "pytest.ini", "setup.cfg", "tox.ini", "package.json",
    "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml",
    "tsconfig.json", "jsconfig.json", "pom.xml", "build.gradle", "build.gradle.kts",
    "settings.gradle", "settings.gradle.kts", "gradlew", "mvnw", "gemfile",
    "gemfile.lock", "rakefile",
}
MAX_WORKSPACE_FILES = 200
MAX_FILE_BYTES = 250_000
MAX_WORKSPACE_BYTES = 8_000_000


class StaleRepositoryError(RuntimeError):
    """Raised when the default branch no longer matches the approved base commit."""


def is_safe_workspace_path(path: str) -> bool:
    if not path or path.startswith("/") or "\\" in path:
        return False
    if any(ord(char) < 32 or ord(char) == 127 for char in path):
        return False
    pure = PurePosixPath(path)
    if any(part in {"", ".", ".."} for part in pure.parts):
        return False
    if any(part in IGNORED_PARTS or part.lower() in SENSITIVE_NAMES for part in pure.parts):
        return False
    if any(part.startswith(".") for part in pure.parts):
        return False
    name = pure.name.lower()
    return (
        is_safe_source_path(path)
        or name in CONFIG_NAMES
        or (name.startswith("requirements") and pure.suffix.lower() == ".txt")
        or name.endswith(".gemspec")
    )


def build_task_workspace(
    repository_url: str,
    branch: str,
    base_commit_sha: str,
    retrieved_paths: list[str],
    diff: str,
    patch_files: list[dict[str, str]],
    source: GitHubRepositorySource | None = None,
) -> dict[str, str]:
    """Fetch the pinned source snapshot, re-validate provenance, and overlay approved files."""
    owned_source = source is None
    repository_source = source or GitHubRepositorySource()
    try:
        repository_name = parse_github_url(repository_url)
        snapshot = repository_source.get_snapshot(repository_name, branch)
        if snapshot.commit_sha != base_commit_sha:
            raise StaleRepositoryError(
                "The repository default branch moved after approval. Re-index and regenerate the patch."
            )

        changes: dict[str, str] = {}
        for item in patch_files:
            path = item.get("path", "")
            content = item.get("content")
            if not is_safe_source_path(path) or not is_safe_workspace_path(path):
                raise ValueError(f"Unsupported or unsafe approved source path: {path}")
            if not isinstance(content, str):
                raise ValueError(f"Approved patch content is missing for: {path}")
            if path in changes:
                raise ValueError(f"Duplicate approved patch path: {path}")
            changes[path] = content

        retrieved = set(retrieved_paths)
        if not changes:
            raise ValueError("The approved task contains no patch files")

        workspace: dict[str, str] = {}
        originals: dict[str, str] = {}
        total_bytes = 0
        eligible = [item for item in snapshot.files if is_safe_workspace_path(item.path)]
        if len(eligible) > MAX_WORKSPACE_FILES:
            raise ValueError(
                f"Repository workspace exceeds {MAX_WORKSPACE_FILES} eligible files; "
                "reduce the repository or raise the reviewed limit."
            )

        tree_by_path = {item.path: item for item in snapshot.files}
        for path in changes:
            tree_item = tree_by_path.get(path)
            if tree_item is None or tree_item.mode != "100644":
                raise ValueError(f"Patch target is not a regular non-executable file at the approved commit: {path}")
            if path not in retrieved:
                raise ValueError(f"Patch target was not retrieved for this task: {path}")

        for item in eligible:
            if item.mode != "100644":
                if item.path in changes:
                    raise ValueError(f"Patch target is not a regular file: {item.path}")
                continue
            if item.size > MAX_FILE_BYTES:
                if item.path in changes or is_safe_source_path(item.path):
                    raise ValueError(f"Workspace source/config file exceeds {MAX_FILE_BYTES} bytes: {item.path}")
                continue
            raw = repository_source.read_blob(repository_name, item.sha, max_bytes=MAX_FILE_BYTES)
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                if is_safe_source_path(item.path) or item.path in changes:
                    raise ValueError(f"Approved source is not valid UTF-8: {item.path}") from exc
                continue
            if "\x00" in text:
                if is_safe_source_path(item.path) or item.path in changes:
                    raise ValueError(f"Approved source contains a NUL byte: {item.path}")
                continue
            total_bytes += len(raw)
            if total_bytes > MAX_WORKSPACE_BYTES:
                raise ValueError(
                    f"Test workspace exceeds {MAX_WORKSPACE_BYTES} bytes; refusing partial checkout."
                )
            workspace[item.path] = text
            if item.path in changes:
                originals[item.path] = text

        missing = set(changes) - set(originals)
        if missing:
            raise ValueError(
                f"Could not load original source for patch target(s): {', '.join(sorted(missing))}"
            )

        validation_errors = validate_patch(diff, changes, retrieved)
        if validation_errors:
            raise ValueError("Approved patch failed apply-time validation: " + "; ".join(validation_errors))
        rebuilt_diff = build_unified_diff(originals, changes)
        if rebuilt_diff != diff:
            raise ValueError(
                "Patch provenance check failed: stored diff does not match pinned source and approved contents"
            )

        workspace.update(changes)
        return workspace
    finally:
        if owned_source:
            repository_source.close()
