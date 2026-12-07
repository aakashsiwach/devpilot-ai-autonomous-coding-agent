from types import SimpleNamespace

from fastapi.testclient import TestClient

import app.main as main_module
from app.agents.patching import build_unified_diff
from app.models import TaskStatus, utcnow
from app.sandbox.runner import SandboxTestResult
from app.store import repositories, tasks


def setup_function():
    repositories.clear()
    tasks.clear()


def create_approved_task(client: TestClient, status: TaskStatus = TaskStatus.APPROVED):
    repository = client.post("/api/v1/repositories", json={
        "name": "sample",
        "clone_url": "https://github.com/example/sample",
    }).json()
    task_payload = client.post("/api/v1/tasks", json={
        "repository_id": repository["id"],
        "description": "Fix token validation and add regression coverage",
    }).json()
    task = tasks[task_payload["id"]]
    original = "def is_valid(token):\n    return True\n"
    updated = "def is_valid(token):\n    return bool(token)\n"
    task.status = status
    task.base_commit_sha = "a" * 40
    task.retrieved_paths = ["app/auth.py"]
    task.patch_files = [{
        "path": "app/auth.py",
        "content": updated,
        "explanation": "Reject empty tokens",
    }]
    task.diff = build_unified_diff({"app/auth.py": original}, {"app/auth.py": updated})
    task.review_approved = True
    task.approved_at = utcnow() if status != TaskStatus.WAITING_APPROVAL else None
    task.approval_comment = "Reviewed"
    return task


def test_execute_requires_human_approval(monkeypatch):
    client = TestClient(main_module.app)
    task = create_approved_task(client, TaskStatus.WAITING_APPROVAL)
    monkeypatch.setattr(main_module.settings, "sandbox_enabled", True)

    response = client.post(f"/api/v1/tasks/{task.id}/execute")

    assert response.status_code == 409
    assert task.status == TaskStatus.WAITING_APPROVAL


def test_execute_is_disabled_without_opt_in(monkeypatch):
    client = TestClient(main_module.app)
    task = create_approved_task(client)
    monkeypatch.setattr(main_module.settings, "sandbox_enabled", False)

    response = client.post(f"/api/v1/tasks/{task.id}/execute")

    assert response.status_code == 503
    assert task.status == TaskStatus.APPROVED


def test_execute_records_passing_sandbox_result(monkeypatch):
    client = TestClient(main_module.app)
    task = create_approved_task(client)
    monkeypatch.setattr(main_module.settings, "sandbox_enabled", True)
    monkeypatch.setattr(main_module, "build_task_workspace", lambda **kwargs: {"app/auth.py": "pass\n"})

    class FakeRunner:
        def run_tests(self, files):
            assert "app/auth.py" in files
            return SandboxTestResult(0, "2 passed in 0.12s", "", duration_seconds=0.12)

    monkeypatch.setattr(main_module, "SandboxRunner", FakeRunner)
    response = client.post(f"/api/v1/tasks/{task.id}/execute")

    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert task.test_result["passed"] is True


def test_execute_marks_failed_tests_and_never_publishes(monkeypatch):
    client = TestClient(main_module.app)
    task = create_approved_task(client)
    monkeypatch.setattr(main_module.settings, "sandbox_enabled", True)
    monkeypatch.setattr(main_module, "build_task_workspace", lambda **kwargs: {"app/auth.py": "pass\n"})

    class FakeRunner:
        def run_tests(self, files):
            return SandboxTestResult(1, "1 failed", "assertion failed")

    monkeypatch.setattr(main_module, "SandboxRunner", FakeRunner)
    response = client.post(f"/api/v1/tasks/{task.id}/execute")

    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert task.test_result["passed"] is False
    assert not task.pull_request_url


def test_publish_requires_passing_sandbox_tests():
    client = TestClient(main_module.app)
    task = create_approved_task(client, TaskStatus.COMPLETED)
    task.test_result = {"exit_code": 1, "passed": False}

    response = client.post(f"/api/v1/tasks/{task.id}/publish")

    assert response.status_code == 409


def test_publish_creates_draft_pr_only_after_tests_pass(monkeypatch):
    client = TestClient(main_module.app)
    task = create_approved_task(client, TaskStatus.COMPLETED)
    task.test_result = {"exit_code": 0, "passed": True, "duration_seconds": 1.0}
    monkeypatch.setattr(main_module.settings, "github_token", "test-token")

    class FakeGitHub:
        def __init__(self, token):
            assert token == "test-token"

        def publish_changes(self, **kwargs):
            assert kwargs["base_commit_sha"] == "a" * 40
            assert kwargs["changes"]["app/auth.py"].startswith("def is_valid")
            return SimpleNamespace(
                pull_request_url="https://github.com/example/sample/pull/7",
                pull_request_number=7,
                branch="devpilot/task-123456789abc",
                commit_sha="b" * 40,
                branch_protection_state="protected",
            )

        def close(self):
            pass

    monkeypatch.setattr(main_module, "GitHubService", FakeGitHub)
    response = client.post(f"/api/v1/tasks/{task.id}/publish")

    assert response.status_code == 200
    assert response.json()["pull_request_number"] == 7
    assert task.pull_request_url.endswith("/pull/7")
    assert task.status == TaskStatus.COMPLETED
