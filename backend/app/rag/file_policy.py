"""Conservative source-file allowlist and size policy for repository indexing."""
from pathlib import PurePosixPath

IGNORED_PARTS = {
    ".git", ".github", ".venv", "venv", "node_modules", "vendor", "dist", "build",
    "__pycache__", ".mypy_cache", ".pytest_cache", ".tox", "coverage", "site-packages",
}
SENSITIVE_NAMES = {".env", ".env.local", ".env.production", "id_rsa", "id_ed25519"}
SUPPORTED_SUFFIXES = {".py", ".java", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".rb"}


def should_index_path(path: str, size: int, max_file_bytes: int = 250_000) -> bool:
    if not path or path.startswith("/") or "\\" in path:
        return False
    parts = PurePosixPath(path).parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        return False
    if any(part in IGNORED_PARTS or part.lower() in SENSITIVE_NAMES for part in parts):
        return False
    if parts[-1].lower() in SENSITIVE_NAMES:
        return False
    if PurePosixPath(path).suffix.lower() not in SUPPORTED_SUFFIXES:
        return False
    if size <= 0 or size > max_file_bytes:
        return False
    return True
