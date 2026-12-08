"""Authenticated client for an externally isolated VM/microVM sandbox service."""
from __future__ import annotations

import base64
import hashlib
import math
import time
from pathlib import PurePosixPath

import httpx

from app.core.config import settings
from app.sandbox.dependencies import dependency_profile_sha256, parse_offline_requirements
from app.sandbox.runner import SandboxTestResult
from app.sandbox.workspace import is_safe_workspace_path
from app.sandbox.profiles import select_test_profiles


class RemoteSandboxRunner:
    """The remote service, not this API container, owns VM/microVM lifecycle and isolation."""

    def __init__(self) -> None:
        if not settings.sandbox_remote_url or not settings.sandbox_remote_token:
            raise RuntimeError("Remote sandbox URL and bearer token are required")
        if not settings.sandbox_remote_url.startswith("https://"):
            raise ValueError("Remote sandbox endpoint must use HTTPS")
        self.base_url = settings.sandbox_remote_url.rstrip("/")
        self.timeout_seconds = settings.sandbox_timeout_seconds

    def run_tests(self, files: dict[str, str]) -> SandboxTestResult:
        if not files or len(files) > 200:
            raise ValueError("Remote sandbox requires 1 to 200 workspace files")
        total_bytes = 0
        safe_files: dict[str, str] = {}
        for path, content in files.items():
            if not is_safe_workspace_path(path):
                raise ValueError(f"Unsafe sandbox workspace path: {path}")
            raw_size = len(content.encode("utf-8"))
            if raw_size > 250_000:
                raise ValueError(f"Sandbox file exceeds per-file limit: {path}")
            total_bytes += raw_size
            safe_files[path] = content
        if total_bytes > 8_000_000:
            raise ValueError("Sandbox workspace exceeds the 8 MB limit")

        dependencies = parse_offline_requirements(safe_files)
        dependency_hash = dependency_profile_sha256(dependencies)
        test_profiles = select_test_profiles(safe_files)
        started = time.monotonic()
        try:
            with httpx.Client(
                timeout=httpx.Timeout(self.timeout_seconds + 20),
                verify=True,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = client.post(
                    f"{self.base_url}/v1/execute",
                    headers={"Authorization": f"Bearer {settings.sandbox_remote_token}"},
                    json={
                        "files": safe_files,
                        "dependencies": dependencies,
                        "dependency_profile_sha256": dependency_hash,
                        "dependency_install_policy": {
                            "mode": "offline-wheelhouse-only",
                            "require_hashes": True,
                            "allow_source_distributions": False,
                            "allow_network": False,
                        },
                        "limits": {
                            "timeout_seconds": self.timeout_seconds,
                            "network": "disabled",
                            "memory": settings.sandbox_memory_limit,
                            "cpus": settings.sandbox_cpus,
                            "pids": settings.sandbox_pids_limit,
                        },
                        "test_profiles": test_profiles,
                        "test_command": ["devpilot-profile-runner"],
                    },
                )
                response.raise_for_status()
                if len(response.content) > 1_000_000:
                    raise ValueError("Remote sandbox response exceeds the 1 MB response limit")
                result = response.json()
        except httpx.HTTPError as exc:
            raise RuntimeError("Remote sandbox request failed") from exc

        if not isinstance(result, dict):
            raise ValueError("Remote sandbox returned an invalid response object")
        exit_code = result.get("exit_code")
        if not isinstance(exit_code, int) or isinstance(exit_code, bool):
            raise ValueError("Remote sandbox returned an invalid exit code")
        timed_out_value = result.get("timed_out", False)
        if not isinstance(timed_out_value, bool):
            raise ValueError("Remote sandbox returned an invalid timeout flag")
        timed_out = timed_out_value
        expected_profiles = [str(profile["id"]) for profile in test_profiles]
        reported_profiles = result.get("profiles")
        if reported_profiles != expected_profiles:
            raise ValueError("Remote sandbox did not confirm every requested test profile")
        stdout_value = result.get("stdout", "")
        stderr_value = result.get("stderr", "")
        if not isinstance(stdout_value, str) or not isinstance(stderr_value, str):
            raise ValueError("Remote sandbox returned invalid test logs")
        stdout = stdout_value[-60_000:]
        stderr = stderr_value[-60_000:]
        try:
            duration = float(result.get("duration_seconds", time.monotonic() - started))
        except (TypeError, ValueError) as exc:
            raise ValueError("Remote sandbox returned an invalid duration") from exc
        if not math.isfinite(duration) or duration < 0:
            raise ValueError("Remote sandbox returned an invalid duration")
        artifact_payloads = result.get("artifacts", [])
        if not isinstance(artifact_payloads, list) or len(artifact_payloads) > 5:
            raise ValueError("Remote sandbox returned an invalid artifact list")
        artifacts = []
        for item in artifact_payloads:
            if not isinstance(item, dict):
                raise ValueError("Remote sandbox returned an invalid artifact")
            filename = str(item.get("filename", ""))
            if not filename or PurePosixPath(filename).name != filename or any(ord(ch) < 32 for ch in filename):
                raise ValueError("Remote sandbox artifact filename is unsafe")
            encoded = str(item.get("content_base64", ""))
            if len(encoded) > 4_200_000:
                raise ValueError("Remote sandbox artifact exceeds the 3 MB limit")
            try:
                raw = base64.b64decode(encoded, validate=True)
            except ValueError as exc:
                raise ValueError("Remote sandbox artifact is not valid base64") from exc
            if len(raw) > 3_000_000:
                raise ValueError("Remote sandbox artifact exceeds the 3 MB limit")
            artifacts.append({
                "filename": filename,
                "media_type": str(item.get("media_type", "application/octet-stream"))[:128],
                "sha256": hashlib.sha256(raw).hexdigest(),
                "content_base64": encoded,
            })
        return SandboxTestResult(
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            timed_out=timed_out,
            duration_seconds=max(0.0, duration),
            artifacts=artifacts,
            profiles=[str(profile["id"]) for profile in test_profiles],
        )
