"""Disposable Docker sandbox for running allowlisted language test profiles without network access.

The Docker daemon socket is a powerful host capability. Enable this runner only on a
trusted development host; production should use a dedicated VM/microVM sandbox service.
"""
from __future__ import annotations

import io
import json
import tarfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from uuid import uuid4

from app.core.config import settings
from app.sandbox.workspace import is_safe_workspace_path
from app.sandbox.profiles import select_test_profiles


@dataclass
class SandboxTestResult:
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool = False
    duration_seconds: float = 0.0
    artifacts: list[dict] = field(default_factory=list)
    profiles: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def as_dict(self) -> dict:
        result = asdict(self)
        result["passed"] = self.passed
        return result


class SandboxRunner:
    def __init__(self) -> None:
        self.timeout_seconds = settings.sandbox_timeout_seconds

    @staticmethod
    def _archive(files: dict[str, str]) -> bytes:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            directories: set[str] = set()
            for path in files:
                if not is_safe_workspace_path(path):
                    raise ValueError(f"Unsafe path in sandbox workspace: {path}")
                pure = Path(path)
                for index in range(1, len(pure.parts)):
                    directories.add("/".join(pure.parts[:index]))
            for directory in sorted(directories, key=lambda value: (value.count("/"), value)):
                info = tarfile.TarInfo(directory)
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                info.uid = 10001
                info.gid = 10001
                info.mtime = 0
                archive.addfile(info)
            for path, content in sorted(files.items()):
                raw = content.encode("utf-8")
                if len(raw) > 250_000:
                    raise ValueError(f"Sandbox file exceeds 250 KB: {path}")
                info = tarfile.TarInfo(path)
                info.size = len(raw)
                info.mode = 0o644
                info.uid = 10001
                info.gid = 10001
                info.mtime = 0
                archive.addfile(info, io.BytesIO(raw))
            ready = tarfile.TarInfo(".devpilot-ready")
            ready.size = 0
            ready.mode = 0o600
            ready.uid = 10001
            ready.gid = 10001
            ready.mtime = 0
            archive.addfile(ready, io.BytesIO(b""))
        return buffer.getvalue()

    def run_tests(self, files: dict[str, str]) -> SandboxTestResult:
        if not settings.sandbox_enabled:
            raise RuntimeError(
                "Sandbox execution is disabled. Configure the isolated Docker runner and set SANDBOX_ENABLED=true."
            )
        if not files:
            raise ValueError("Cannot run tests with an empty repository workspace")
        if len(files) > 200:
            raise ValueError("Sandbox workspace exceeds the 200-file limit")

        profiles = select_test_profiles(files)

        try:
            import docker
        except ImportError as exc:
            raise RuntimeError("Install the Docker Python SDK to enable sandbox execution") from exc

        client = docker.from_env(timeout=self.timeout_seconds + 30)
        run_id = uuid4().hex
        container = None
        started = time.monotonic()
        try:
            image_context = Path(__file__).resolve().parents[2] / "sandbox_image"
            try:
                client.images.get(settings.sandbox_image)
            except docker.errors.ImageNotFound:
                client.images.build(
                    path=str(image_context),
                    dockerfile="Dockerfile",
                    tag=settings.sandbox_image,
                    rm=True,
                    pull=False,
                )

            container = client.containers.create(
                image=settings.sandbox_image,
                name=f"devpilot-test-{run_id}",
                command=["python", "/opt/devpilot/entrypoint.py"],
                detach=True,
                network_mode="none",
                read_only=True,
                cap_drop=["ALL"],
                security_opt=["no-new-privileges:true"],
                mem_limit=settings.sandbox_memory_limit,
                nano_cpus=int(settings.sandbox_cpus * 1_000_000_000),
                pids_limit=settings.sandbox_pids_limit,
                user="10001:10001",
                tmpfs={
                    "/tmp": "rw,noexec,nosuid,nodev,size=64m",
                    "/workspace": "rw,noexec,nosuid,nodev,size=64m",
                },
                log_config=docker.types.LogConfig(
                    type="json-file",
                    config={"max-size": "1m", "max-file": "1"},
                ),
                environment={
                    "HOME": "/tmp",
                    "PYTHONDONTWRITEBYTECODE": "1",
                    "PYTHONNOUSERSITE": "1",
                    "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
                    "DEVPILOT_TEST_TIMEOUT": str(self.timeout_seconds),
                    "DEVPILOT_TEST_PROFILES": json.dumps(profiles),
                },
            )
            container.start()
            if not container.put_archive("/workspace", self._archive(files)):
                raise RuntimeError("Could not transfer the approved source snapshot to the sandbox")

            deadline = time.monotonic() + self.timeout_seconds + 12
            while time.monotonic() < deadline:
                container.reload()
                if container.status in {"exited", "dead"}:
                    break
                time.sleep(0.25)
            else:
                container.kill()
                return SandboxTestResult(
                    exit_code=124,
                    stdout="Sandbox wall-clock limit exceeded; container was terminated.",
                    stderr="",
                    timed_out=True,
                    duration_seconds=round(time.monotonic() - started, 3),
                    profiles=[str(profile["id"]) for profile in profiles],
                )

            state = container.attrs.get("State", {})
            output = container.logs(stdout=True, stderr=True, tail=1000)
            decoded = output.decode("utf-8", errors="replace")[-60_000:]
            exit_code = state.get("ExitCode")
            timed_out = exit_code == 124
            return SandboxTestResult(
                exit_code=exit_code,
                stdout=decoded,
                stderr="",
                timed_out=timed_out,
                duration_seconds=round(time.monotonic() - started, 3),
                profiles=[str(profile["id"]) for profile in profiles],
            )
        finally:
            if container is not None:
                try:
                    container.remove(force=True)
                except Exception:
                    pass
            client.close()
