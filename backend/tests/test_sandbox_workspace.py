from types import SimpleNamespace

import pytest

from app.sandbox.workspace import (
    StaleRepositoryError,
    build_task_workspace,
    is_safe_workspace_path,
)


class FakeSource:
    def __init__(self, commit_sha="a" * 40):
        self.commit_sha = commit_sha
        self.closed = False
        self.files = {
            "app/auth.py": "def valid(token):\n    return True\n",
            "tests/test_auth.py": "from app.auth import valid\n\ndef test_valid():\n    assert valid('x')\n",
            "pyproject.toml": "[tool.pytest.ini_options]\ntestpaths = ['tests']\n",
            ".env": "SECRET=do-not-copy\n",
            "app/link.py": "app/auth.py\n",
        }

    def get_snapshot(self, repository, branch):
        items = [
            SimpleNamespace(path=path, sha=str(index + 1).zfill(40), size=len(content.encode()), mode=(
                "120000" if path == "app/link.py" else "100644"
            ))
            for index, (path, content) in enumerate(self.files.items())
        ]
        return SimpleNamespace(commit_sha=self.commit_sha, files=items)

    def read_blob(self, repository, sha, max_bytes):
        index = int(sha) - 1
        return list(self.files.values())[index].encode()

    def close(self):
        self.closed = True


def test_safe_workspace_policy_excludes_secrets_and_generated_dirs():
    assert is_safe_workspace_path("tests/test_auth.py")
    assert is_safe_workspace_path("pyproject.toml")
    assert not is_safe_workspace_path(".env")
    assert not is_safe_workspace_path(".venv/lib/site.py")
    assert not is_safe_workspace_path("../outside.py")
    assert not is_safe_workspace_path("app/bad\\x00name.py")


def test_workspace_is_pinned_validated_and_patch_is_applied():
    source = FakeSource()
    original = source.files["app/auth.py"]
    updated = "def valid(token):\n    return bool(token)\n"
    from app.agents.patching import build_unified_diff
    diff = build_unified_diff({"app/auth.py": original}, {"app/auth.py": updated})

    workspace = build_task_workspace(
        "https://github.com/example/project",
        "main",
        "a" * 40,
        ["app/auth.py"],
        diff,
        [{"path": "app/auth.py", "content": updated}],
        source=source,
    )

    assert workspace["app/auth.py"] == updated
    assert "tests/test_auth.py" in workspace
    assert ".env" not in workspace
    assert "app/link.py" not in workspace


def test_workspace_rejects_stale_default_branch():
    with pytest.raises(StaleRepositoryError):
        build_task_workspace(
            "https://github.com/example/project",
            "main",
            "b" * 40,
            ["app/auth.py"],
            "diff",
            [{"path": "app/auth.py", "content": "pass\n"}],
            source=FakeSource(),
        )


def test_workspace_rejects_patch_for_unretrieved_path():
    source = FakeSource()
    with pytest.raises(ValueError, match="not retrieved"):
        build_task_workspace(
            "https://github.com/example/project",
            "main",
            "a" * 40,
            [],
            "--- a/app/auth.py\n+++ b/app/auth.py\n@@ -1 +1 @@\n-def valid(token):\n+pass\n",
            [{"path": "app/auth.py", "content": "pass\n"}],
            source=source,
        )



def test_workspace_accepts_multi_language_source_patch_and_lockfiles():
    from app.agents.patching import build_unified_diff

    source = FakeSource()
    source.files.update({
        "src/Main.java": "class Main { int value() { return 1; } }\n",
        "package.json": '{"scripts":{"test":"node --test"}}\n',
        "package-lock.json": '{"lockfileVersion":3}\n',
    })
    updated = "class Main { int value() { return 2; } }\n"
    diff = build_unified_diff(
        {"src/Main.java": source.files["src/Main.java"]},
        {"src/Main.java": updated},
    )
    workspace = build_task_workspace(
        "https://github.com/example/project",
        "main",
        "a" * 40,
        ["src/Main.java"],
        diff,
        [{"path": "src/Main.java", "content": updated}],
        source=source,
    )
    assert workspace["src/Main.java"] == updated
    assert "package.json" in workspace
    assert "package-lock.json" in workspace
