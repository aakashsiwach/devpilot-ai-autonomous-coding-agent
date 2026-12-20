"""Fixed, no-shell multi-language test-profile runner inside the isolated sandbox."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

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
    "npm_config_offline": "true",
    "npm_config_audit": "false",
    "npm_config_fund": "false",
    "BUNDLE_FROZEN": "true",
    "BUNDLE_ALLOW_OFFLINE_INSTALL": "false",
}
ROOT = Path("/workspace")
JAVA_OUTPUT = Path("/tmp/devpilot-java-classes")


def safe_relative(value: str) -> bool:
    candidate = Path(value)
    return (
        bool(value)
        and not candidate.is_absolute()
        and "\\" not in value
        and all(part not in {"", ".", ".."} and not part.startswith(".") for part in candidate.parts)
    )


def profile_command(profile: dict) -> tuple[str, list[str]]:
    profile_id = profile.get("id")
    if profile_id == "python-pytest":
        return "python-pytest", [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    if profile_id == "node-package-test":
        return "node-package-test", ["npm", "test"]
    if profile_id == "node-test":
        return "node-test", ["node", "--test"]
    if profile_id == "typescript-test":
        return "typescript-test", ["tsx", "--test"]
    if profile_id == "java-maven-test":
        return "java-maven-test", ["mvn", "--offline", "-B", "-ntp", "test"]
    if profile_id == "java-gradle-test":
        return "java-gradle-test", ["gradle", "--offline", "test"]
    if profile_id == "java-compile":
        source_paths = profile.get("source_paths", [])
        if not isinstance(source_paths, list) or not source_paths:
            raise ValueError("Java compile profile must include source paths")
        for value in source_paths:
            if not isinstance(value, str) or not safe_relative(value) or not value.endswith(".java"):
                raise ValueError("Java compile profile contains an unsafe source path")
        JAVA_OUTPUT.mkdir(parents=True, exist_ok=True)
        return "java-compile", ["javac", "-proc:none", "-d", str(JAVA_OUTPUT), *source_paths]
    if profile_id == "ruby-bundle-test":
        return "ruby-bundle-test", ["bundle", "exec", "rake", "test"]
    if profile_id == "ruby-minitest":
        return "ruby-minitest", [
            "ruby", "-Itest", "-e",
            'files = Dir.glob("{test,tests}/**/*_test.rb").sort; '
            'abort("No Ruby Minitest files found") if files.empty?; '
            'files.each { |file| require File.expand_path(file) }',
        ]
    raise ValueError(f"Unapproved sandbox test profile: {profile_id}")


def load_profiles() -> list[tuple[str, list[str]]]:
    raw = os.environ.get("DEVPILOT_TEST_PROFILES", "[]")
    profiles = json.loads(raw)
    if not isinstance(profiles, list) or not profiles or len(profiles) > 5:
        raise ValueError("Sandbox requires between one and five approved test profiles")
    commands = []
    for profile in profiles:
        if not isinstance(profile, dict):
            raise ValueError("Sandbox test profile must be an object")
        commands.append(profile_command(profile))
    return commands


try:
    profiles = load_profiles()
except Exception as exc:
    print(f"Invalid approved test profile: {str(exc)[:1000]}", file=sys.stderr)
    raise SystemExit(64)

started = time.monotonic()
for profile_name, command in profiles:
    remaining = timeout - (time.monotonic() - started)
    if remaining <= 0:
        print(f"Sandbox wall-clock limit reached before {profile_name}.", file=sys.stderr)
        raise SystemExit(124)
    print(f"===== DevPilot profile: {profile_name} =====", flush=True)
    try:
        result = subprocess.run(
            command,
            cwd=ROOT,
            env=environment,
            text=True,
            capture_output=True,
            timeout=remaining,
            check=False,
            shell=False,
        )
    except FileNotFoundError as exc:
        print(f"Required runtime for {profile_name} is not installed: {exc.filename}", file=sys.stderr)
        raise SystemExit(69)
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        if stdout:
            print(stdout, end="")
        if stderr:
            print(stderr, end="", file=sys.stderr)
        print(f"{profile_name} exceeded the {timeout}s sandbox timeout.", file=sys.stderr)
        raise SystemExit(124)
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if result.returncode:
        print(f"Profile {profile_name} failed with exit code {result.returncode}.", file=sys.stderr)
        raise SystemExit(result.returncode)

print(f"All {len(profiles)} sandbox profile(s) passed in {time.monotonic() - started:.2f}s.")
