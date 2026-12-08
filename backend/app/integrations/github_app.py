"""Short-lived, least-privilege GitHub App installation-token provider."""
from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

import httpx
import jwt

from app.core.config import settings


class GitHubAppTokenProvider:
    def __init__(self) -> None:
        self._tokens: dict[tuple[str, str], tuple[str, float]] = {}

    def _private_key(self) -> str:
        if settings.github_app_private_key:
            return settings.github_app_private_key.replace("\\n", "\n")
        if settings.github_app_private_key_path:
            return Path(settings.github_app_private_key_path).read_text(encoding="utf-8")
        raise RuntimeError("GitHub App private key is not configured")

    def get_token(self, repository: str, access: str = "read") -> str:
        if "/" not in repository or access not in {"read", "write"}:
            raise ValueError("A full owner/repository and read or write access are required")
        cache_key = (repository.lower(), access)
        cached = self._tokens.get(cache_key)
        if cached and time.time() < cached[1] - 90:
            return cached[0]
        if not settings.github_app_id or not settings.github_app_installation_id:
            raise RuntimeError("GitHub App ID and installation ID are required")

        now = int(time.time())
        app_jwt = jwt.encode(
            {"iat": now - 30, "exp": now + 540, "iss": settings.github_app_id},
            self._private_key(),
            algorithm="RS256",
        )
        permissions = {
            "metadata": "read",
            "contents": "read" if access == "read" else "write",
        }
        if access == "write":
            permissions["pull_requests"] = "write"
        with httpx.Client(timeout=httpx.Timeout(15), follow_redirects=False) as client:
            response = client.post(
                f"https://api.github.com/app/installations/{settings.github_app_installation_id}/access_tokens",
                headers={
                    "Accept": "application/vnd.github+json",
                    "Authorization": f"Bearer {app_jwt}",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
                json={
                    "repositories": [repository.split("/", 1)[1]],
                    "permissions": permissions,
                },
            )
            response.raise_for_status()
            payload = response.json()
        token = payload.get("token")
        if not token:
            raise RuntimeError("GitHub App token exchange returned no token")
        expires_at = payload.get("expires_at")
        remaining = 3300.0
        if expires_at:
            from datetime import datetime
            remaining = max(60.0, (datetime.fromisoformat(expires_at.replace("Z", "+00:00")).timestamp() - time.time()))
        self._tokens[cache_key] = (str(token), time.time() + min(3300.0, remaining))
        return str(token)


@lru_cache
def _provider() -> GitHubAppTokenProvider:
    return GitHubAppTokenProvider()


def get_github_token(repository: str | None = None, access: str = "read") -> str | None:
    if settings.github_app_id or settings.github_app_installation_id:
        if not repository:
            raise ValueError("Repository scope is required for GitHub App authentication")
        return _provider().get_token(repository, access)
    return settings.github_token
