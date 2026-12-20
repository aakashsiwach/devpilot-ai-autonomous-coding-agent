"""Deterministic allowlisted sandbox test-profile selection.

The LLM never chooses executable commands. Profiles are derived from the pinned project
files and resolved by the sandbox image/remote executor from an allowlist.
"""
from __future__ import annotations

from pathlib import PurePosixPath

from app.rag.parser import detect_language

PROFILE_IDS = {
    "python-pytest",
    "node-package-test",
    "node-test",
    "typescript-test",
    "java-maven-test",
    "java-gradle-test",
    "java-compile",
    "ruby-bundle-test",
    "ruby-minitest",
}


def select_test_profiles(files: dict[str, str]) -> list[dict[str, object]]:
    paths = set(files)
    languages = {
        language
        for path in paths
        if (language := detect_language(path)) is not None
    }
    profiles: list[dict[str, object]] = []

    if "python" in languages:
        profiles.append({"id": "python-pytest"})

    if "javascript" in languages or "typescript" in languages:
        if "package.json" in paths or any(path.endswith("/package.json") for path in paths):
            profiles.append({"id": "node-package-test"})
        elif "typescript" in languages:
            profiles.append({"id": "typescript-test"})
        else:
            profiles.append({"id": "node-test"})

    if "java" in languages:
        if "pom.xml" in paths or any(path.endswith("/pom.xml") for path in paths):
            profiles.append({"id": "java-maven-test"})
        elif any(PurePosixPath(path).name.lower() in {"build.gradle", "build.gradle.kts"} for path in paths):
            profiles.append({"id": "java-gradle-test"})
        else:
            profiles.append({
                "id": "java-compile",
                "source_paths": sorted(path for path in paths if detect_language(path) == "java"),
            })

    if "ruby" in languages:
        if "Gemfile" in paths and "Rakefile" in paths:
            profiles.append({"id": "ruby-bundle-test"})
        else:
            profiles.append({"id": "ruby-minitest"})

    unique: dict[str, dict[str, object]] = {}
    for profile in profiles:
        profile_id = str(profile["id"])
        if profile_id not in PROFILE_IDS:
            raise ValueError(f"Unsupported sandbox test profile: {profile_id}")
        unique.setdefault(profile_id, profile)
    if not unique:
        raise ValueError("No supported-language source files were found for sandbox execution")
    return list(unique.values())
