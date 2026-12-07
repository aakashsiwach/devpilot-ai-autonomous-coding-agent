"""Read-only GitHub repository source. It never executes or clones repository code."""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from urllib.parse import quote, urlparse

import httpx


_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def parse_github_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if (
        parsed.scheme != "https"
        or parsed.hostname != "github.com"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Only plain HTTPS GitHub.com repository URLs are supported")
    parts = [part for part in parsed.path.strip("/").split("/") if part]
    if len(parts) != 2:
        raise ValueError("Expected a repository URL like https://github.com/owner/repo")
    owner, name = parts
    if name.endswith(".git"):
        name = name[:-4]
    repository = f"{owner}/{name}"
    if not _REPO_RE.fullmatch(repository):
        raise ValueError("Invalid GitHub repository path")
    return repository


@dataclass(frozen=True)
class GitTreeFile:
    path: str
    sha: str
    size: int
    mode: str = "100644"


@dataclass(frozen=True)
class RepositorySnapshot:
    repository: str
    commit_sha: str
    files: list[GitTreeFile]


class GitHubRepositorySource:
    """Uses the GitHub REST API, with an optional token for private repositories."""

    def __init__(self, token: str | None = None, timeout_seconds: float = 20.0) -> None:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.client = httpx.Client(
            base_url="https://api.github.com",
            headers=headers,
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=False,
        )

    def close(self) -> None:
        self.client.close()

    def _get_json(self, path: str) -> dict:
        response = self.client.get(path)
        if response.status_code == 404:
            raise ValueError("GitHub repository, branch, or object was not found or is not accessible")
        if response.status_code == 403:
            raise RuntimeError("GitHub API rate limit or permission error")
        response.raise_for_status()
        return response.json()

    def get_snapshot(self, repository: str, branch: str) -> RepositorySnapshot:
        if not _REPO_RE.fullmatch(repository):
            raise ValueError("Invalid repository identifier")
        if not branch or len(branch) > 250:
            raise ValueError("Invalid branch or commit reference")
        encoded_branch = quote(branch, safe="")
        commit = self._get_json(f"/repos/{repository}/commits/{encoded_branch}")
        commit_sha = commit.get("sha")
        if not isinstance(commit_sha, str) or not commit_sha:
            raise RuntimeError("GitHub did not return a commit SHA")
        tree = self._get_json(f"/repos/{repository}/git/trees/{commit_sha}?recursive=1")
        if tree.get("truncated"):
            raise RuntimeError("GitHub returned a truncated repository tree; refusing partial indexing")
        files = [
            GitTreeFile(
                path=item["path"],
                sha=item["sha"],
                size=int(item.get("size") or 0),
                mode=item.get("mode", "100644"),
            )
            for item in tree.get("tree", [])
            if item.get("type") == "blob" and item.get("path") and item.get("sha")
        ]
        return RepositorySnapshot(repository, commit_sha, files)

    def read_blob(self, repository: str, sha: str, max_bytes: int) -> bytes:
        if not _REPO_RE.fullmatch(repository) or not re.fullmatch(r"[a-fA-F0-9]{40,64}", sha):
            raise ValueError("Invalid repository or Git object SHA")
        payload = self._get_json(f"/repos/{repository}/git/blobs/{sha}")
        if payload.get("encoding") != "base64":
            raise RuntimeError("Unsupported GitHub blob encoding")
        content = base64.b64decode(payload.get("content", ""), validate=False)
        if len(content) > max_bytes:
            raise ValueError("Repository file exceeds configured size limit")
        return content
