"""Strict parsing for offline, hash-pinned Python dependency manifests."""
from __future__ import annotations

import hashlib
import json
import re
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

MAX_MANIFEST_BYTES = 64_000
MAX_DEPENDENCIES = 200
_HASH = re.compile(r"--hash=sha256:([a-fA-F0-9]{64})\Z")


def parse_offline_requirements(files: dict[str, str]) -> list[dict]:
    """Accept only exact-version, SHA-256-pinned requirements from trusted lock manifests.

    The remote executor must resolve these hashes only against its prebuilt offline wheelhouse.
    VCS, URL, editable, index, nested-include, marker and unpinned requirements are rejected.
    """
    manifests = sorted(
        (path, content)
        for path, content in files.items()
        if path.rsplit("/", 1)[-1].lower().startswith("requirements")
        and path.lower().endswith(".txt")
    )
    dependencies: list[dict] = []
    seen: set[str] = set()

    for path, content in manifests:
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_MANIFEST_BYTES:
            raise ValueError(f"Dependency manifest exceeds {MAX_MANIFEST_BYTES} bytes: {path}")
        for line_number, raw_line in enumerate(content.splitlines(), start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("-") or "\\" in line:
                raise ValueError(f"Unsupported pip option or continuation in {path}:{line_number}")
            if " @ " in line or line.startswith(("git+", "https://", "http://")):
                raise ValueError(f"Direct URLs and VCS dependencies are not allowed in {path}:{line_number}")
            parts = line.split()
            if len(parts) < 2:
                raise ValueError(
                    f"Dependencies must be exact-version and SHA-256 pinned in {path}:{line_number}"
                )
            requirement_text, *hash_tokens = parts
            if any(_HASH.fullmatch(token) is None for token in hash_tokens):
                raise ValueError(f"Only SHA-256 wheel hashes are allowed in {path}:{line_number}")
            try:
                requirement = Requirement(requirement_text)
            except InvalidRequirement as exc:
                raise ValueError(f"Invalid requirement in {path}:{line_number}") from exc

            if requirement.url or requirement.marker or requirement.extras:
                raise ValueError(
                    f"Direct URLs, markers and extras are not allowed in {path}:{line_number}"
                )
            specifiers = list(requirement.specifier)
            if (
                len(specifiers) != 1
                or specifiers[0].operator != "=="
                or "*" in specifiers[0].version
            ):
                raise ValueError(
                    f"Dependency must use an exact == version pin in {path}:{line_number}"
                )

            package = canonicalize_name(requirement.name)
            if package in seen:
                raise ValueError(f"Duplicate dependency declaration for {package}")
            seen.add(package)
            hashes = sorted({token.split(":", 1)[1].lower() for token in hash_tokens})
            dependencies.append({
                "name": package,
                "version": specifiers[0].version,
                "sha256_hashes": hashes,
                "source_manifest": path,
            })
            if len(dependencies) > MAX_DEPENDENCIES:
                raise ValueError(f"Dependency manifest exceeds {MAX_DEPENDENCIES} packages")

    return dependencies


def dependency_profile_sha256(dependencies: list[dict]) -> str:
    normalized = json.dumps(dependencies, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
