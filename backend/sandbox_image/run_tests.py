"""Fixed, no-shell pytest entrypoint inside the isolated sandbox."""
from __future__ import annotations

import os
import subprocess
import sys

timeout = int(os.environ.get("DEVPILOT_TEST_TIMEOUT", "90"))
environment = {
    "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
    "HOME": "/tmp",
    "TMPDIR": "/tmp",
    "PYTHONPATH": "/workspace",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1",
    "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    "PIP_NO_INDEX": "1",
    "PIP_DISABLE_PIP_VERSION_CHECK": "1",
}
command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]

try:
    result = subprocess.run(
        command,
        cwd="/workspace",
        env=environment,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    raise SystemExit(result.returncode)
except subprocess.TimeoutExpired as exc:
    stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
    stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
    if stdout:
        print(stdout, end="")
    if stderr:
        print(stderr, end="", file=sys.stderr)
    print(f"Pytest exceeded the {timeout}s test timeout.", file=sys.stderr)
    raise SystemExit(124)
