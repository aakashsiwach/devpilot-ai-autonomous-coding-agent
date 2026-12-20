import io
import tarfile

import pytest

from app.sandbox.runner import SandboxRunner


def test_sandbox_archive_contains_files_and_ready_marker():
    archive = SandboxRunner._archive({
        "app/main.py": "print('safe')\n",
        "pytest.ini": "[pytest]\n",
    })
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        names = set(tar.getnames())
    assert "app" in names
    assert "app/main.py" in names
    assert "pytest.ini" in names
    assert ".devpilot-ready" in names


def test_sandbox_archive_rejects_path_traversal():
    with pytest.raises(ValueError, match="Unsafe path"):
        SandboxRunner._archive({"../outside.py": "print('no')"})



def test_sandbox_archive_accepts_supported_languages_and_manifests():
    archive = SandboxRunner._archive({
        "src/Main.java": "class Main {}\n",
        "src/main.ts": "export const value: number = 1;\n",
        "package.json": '{"scripts":{"test":"node --test"}}\n',
        "package-lock.json": '{"lockfileVersion":3}\n',
        "pom.xml": "<project/>\n",
    })
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        names = set(tar.getnames())
    assert {"src/Main.java", "src/main.ts", "package.json", "package-lock.json", "pom.xml"} <= names
