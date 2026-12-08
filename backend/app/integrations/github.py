"""GitHub branch/commit/draft-PR writer, gated by approved tests and human action."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import quote

import httpx

from app.agents.patching import is_safe_source_path


_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_BRANCH_RE = re.compile(r"^devpilot/task-[a-f0-9]{8,32}$")


@dataclass
class PullRequestDraft:
    title: str
    body: str
    branch: str
    base_branch: str


@dataclass
class PublishResult:
    pull_request_url: str
    pull_request_number: int
    branch: str
    commit_sha: str
    branch_protection_state: str = "unknown"


class GitHubService:
    """Uses a fine-grained token locally; use short-lived GitHub App tokens in production."""

    def __init__(self, token: str | None, timeout_seconds: float = 20.0) -> None:
        if not token:
            raise RuntimeError("GITHUB_TOKEN is required to publish a Pull Request")
        self.client = httpx.Client(
            base_url="https://api.github.com",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=False,
        )

    def close(self) -> None:
        self.client.close()

    def _request(self, method: str, path: str, **kwargs) -> dict | list:
        response = self.client.request(method, path, **kwargs)
        if response.is_error:
            # Deliberately exclude request headers and token-bearing client state from errors.
            detail = response.text[:800]
            raise RuntimeError(f"GitHub {method} {path} failed ({response.status_code}): {detail}")
        return response.json() if response.content else {}

    def publish_changes(
        self,
        repository: str,
        base_branch: str,
        base_commit_sha: str,
        task_id: str,
        title: str,
        body: str,
        changes: dict[str, str],
    ) -> PublishResult:
        if not _REPO_RE.fullmatch(repository):
            raise ValueError("Invalid GitHub repository identifier")
        short_id = re.sub(r"[^a-f0-9]", "", task_id.lower())[:12]
        if len(short_id) < 8:
            raise ValueError("Invalid task identifier for Git branch creation")
        if not changes or len(changes) > 3:
            raise ValueError("A Pull Request must contain between one and three changed files")
        for path, content in changes.items():
            if not is_safe_source_path(path):
                raise ValueError(f"Unsafe GitHub write path: {path}")
            if len(content.encode("utf-8")) > 250_000:
                raise ValueError(f"GitHub write file exceeds 250 KB: {path}")

        if not base_branch or len(base_branch) > 250 or base_branch.startswith("-"):
            raise ValueError("Invalid base branch")
        encoded_base_branch = quote(base_branch, safe="")
        repository_metadata = self._request("GET", f"/repos/{repository}")
        permissions = repository_metadata.get("permissions") or {}
        if permissions and permissions.get("push") is False:
            raise PermissionError("GitHub identity lacks repository contents write permission")
        try:
            self._request("GET", f"/repos/{repository}/branches/{encoded_base_branch}/protection")
            branch_protection_state = "protected"
        except RuntimeError as exc:
            if "(404)" in str(exc):
                branch_protection_state = "not_detected"
            elif "(403)" in str(exc):
                branch_protection_state = "unknown"
            else:
                raise
        head = self._request("GET", f"/repos/{repository}/commits/{encoded_base_branch}")
        if head.get("sha") != base_commit_sha:
            raise RuntimeError("The base branch moved after tests. Re-index and regenerate before publishing.")

        base_commit = self._request("GET", f"/repos/{repository}/git/commits/{base_commit_sha}")
        base_tree_sha = base_commit.get("tree", {}).get("sha")
        if not base_tree_sha:
            raise RuntimeError("GitHub did not return the base commit tree")

        tree_entries: list[dict] = []
        for path, content in sorted(changes.items()):
            blob = self._request(
                "POST",
                f"/repos/{repository}/git/blobs",
                json={"content": content, "encoding": "utf-8"},
            )
            tree_entries.append({
                "path": path,
                "mode": "100644",
                "type": "blob",
                "sha": blob["sha"],
            })

        tree = self._request(
            "POST",
            f"/repos/{repository}/git/trees",
            json={"base_tree": base_tree_sha, "tree": tree_entries},
        )
        commit = self._request(
            "POST",
            f"/repos/{repository}/git/commits",
            json={
                "message": f"devpilot: implement approved task {task_id}",
                "tree": tree["sha"],
                "parents": [base_commit_sha],
            },
        )
        branch = f"devpilot/task-{short_id}"
        existing_ref = None
        ref_path = f"/repos/{repository}/git/ref/heads/{branch}"
        try:
            existing_ref = self._request("GET", ref_path)
        except RuntimeError as exc:
            if "(404)" not in str(exc):
                raise

        if existing_ref:
            existing_sha = existing_ref.get("object", {}).get("sha")
            existing_commit = self._request("GET", f"/repos/{repository}/git/commits/{existing_sha}")
            parents = [item.get("sha") for item in existing_commit.get("parents", [])]
            if existing_commit.get("tree", {}).get("sha") != tree["sha"] or base_commit_sha not in parents:
                raise RuntimeError("A conflicting DevPilot branch already exists; refusing to overwrite it.")
            commit_sha = existing_sha
        else:
            self._request(
                "POST",
                f"/repos/{repository}/git/refs",
                json={"ref": f"refs/heads/{branch}", "sha": commit["sha"]},
            )
            commit_sha = commit["sha"]

        existing_prs = self._request(
            "GET",
            f"/repos/{repository}/pulls",
            params={"head": f"{repository.split('/')[0]}:{branch}", "base": base_branch, "state": "open"},
        )
        if existing_prs:
            pr = existing_prs[0]
        else:
            pr = self._request(
                "POST",
                f"/repos/{repository}/pulls",
                json={
                    "title": title[:240],
                    "body": body,
                    "head": branch,
                    "base": base_branch,
                    "draft": True,
                    "maintainer_can_modify": False,
                },
            )
        return PublishResult(
            pull_request_url=pr["html_url"],
            pull_request_number=int(pr["number"]),
            branch=branch,
            commit_sha=commit_sha,
            branch_protection_state=branch_protection_state,
        )
