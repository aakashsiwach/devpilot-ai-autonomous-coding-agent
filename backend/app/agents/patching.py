"""Patch construction and language-aware, conservative validation.

The agent only proposes edits to indexed, retrieved source files. This module never writes
files, runs code, or calls GitHub write APIs.
"""
from __future__ import annotations

import ast
import difflib
from pathlib import PurePosixPath

from app.rag.parser import detect_language, source_syntax_error


def is_safe_source_path(path: str) -> bool:
    if not path or path.startswith("/") or "\\" in path:
        return False
    if any(ord(char) < 32 or ord(char) == 127 for char in path):
        return False
    pure = PurePosixPath(path)
    if any(part in {"", ".", ".."} for part in pure.parts):
        return False
    return detect_language(path) is not None


def build_unified_diff(originals: dict[str, str], updates: dict[str, str]) -> str:
    sections: list[str] = []
    for path in sorted(updates):
        original = originals.get(path)
        if original is None:
            raise ValueError(f"Patch target is not in retrieved source context: {path}")
        if original == updates[path]:
            continue
        diff = difflib.unified_diff(
            original.splitlines(keepends=True),
            updates[path].splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
            n=3,
        )
        sections.extend(diff)
    return "".join(sections)


def validate_patch(
    diff: str,
    updates: dict[str, str],
    retrieved_paths: set[str],
    max_files: int = 3,
    max_diff_chars: int = 80_000,
) -> list[str]:
    errors: list[str] = []
    if not diff.strip():
        return ["Generated patch is empty"]
    if len(diff) > max_diff_chars:
        return ["Generated patch exceeds the configured size limit"]
    if not updates:
        return ["No file changes were returned"]
    if len(updates) > max_files:
        return [f"Patch changes more than {max_files} files"]

    seen_paths: set[str] = set()
    lines = diff.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("--- "):
            if index + 1 >= len(lines) or not lines[index + 1].startswith("+++ "):
                errors.append("Malformed unified diff file headers")
                break
            old_path = line[4:]
            new_path = lines[index + 1][4:]
            if not old_path.startswith("a/") or not new_path.startswith("b/"):
                errors.append("Patch must use repository-relative a/ and b/ paths")
            else:
                old_name = old_path[2:]
                new_name = new_path[2:]
                if old_name != new_name:
                    errors.append("File additions, deletions and renames are not allowed")
                if not is_safe_source_path(new_name):
                    errors.append(f"Unsafe or unsupported patch path: {new_name}")
                if new_name not in retrieved_paths:
                    errors.append(f"Patch path was not retrieved for this task: {new_name}")
                seen_paths.add(new_name)
            index += 2
            continue
        if line.startswith("+++ ") or line.startswith("@@ ") or line.startswith("diff --git"):
            if line.startswith("@@ "):
                index += 1
                continue
            errors.append("Unexpected unified diff header")
            index += 1
            continue
        if not line.startswith((" ", "+", "-", "\\ No newline")):
            errors.append("Unexpected content outside a unified diff hunk")
        index += 1

    if seen_paths != set(updates):
        errors.append("Unified diff paths do not exactly match generated file changes")

    for path, content in updates.items():
        if not is_safe_source_path(path):
            errors.append(f"Unsafe or unsupported patch path: {path}")
            continue
        if path not in retrieved_paths:
            errors.append(f"Patch path was not retrieved for this task: {path}")
        if len(content.encode("utf-8")) > 250_000:
            errors.append(f"Updated file exceeds 250 KB: {path}")
            continue

        language = detect_language(path)
        if language == "python":
            try:
                ast.parse(content, filename=path)
            except SyntaxError as exc:
                errors.append(f"Updated Python file has a syntax error ({path}:{exc.lineno}): {exc.msg}")
        else:
            syntax_error = source_syntax_error(path, content)
            if syntax_error:
                errors.append(f"Updated source file is not syntactically valid ({path}): {syntax_error}")

    if not any(line.startswith("@@ ") for line in lines):
        errors.append("Unified diff contains no hunks")
    if not any(line.startswith("+") and not line.startswith("+++") for line in lines):
        errors.append("Unified diff contains no additions")
    if not any(line.startswith("-") and not line.startswith("---") for line in lines):
        errors.append("Unified diff contains no removals")
    return errors
