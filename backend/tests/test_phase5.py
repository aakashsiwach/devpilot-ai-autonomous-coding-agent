import base64
import hashlib
import hmac

import jwt
import pytest
import time

from app.agents.repair import build_repair_instruction
from app.core.config import Settings, settings
from app.integrations.github_webhooks import _apply_event, _matches_task_repository, _signature_valid
from app.models import Task
from app.persistence import aggregate_metrics
from app.store import repositories
from app.sandbox.remote import RemoteSandboxRunner


def test_repair_prompt_marks_logs_untrusted_and_bounds_them():
    result = {
        "exit_code": 1,
        "timed_out": False,
        "stdout": "x" * 20000,
        "stderr": "Traceback: failing assertion",
    }
    prompt = build_repair_instruction("Fix the parser", result, 1, 2)

    assert "Fix the parser" in prompt
    assert "AUTONOMOUS TEST-FAILURE REPAIR REQUEST" in prompt
    assert "UNTRUSTED" in prompt
    assert "human must approve this new patch before tests run" in prompt.lower()
    assert len(prompt) < 15000


def test_webhook_signature_uses_sha256_hmac():
    secret = "test-webhook-secret"
    payload = b'{"action":"completed"}'
    digest = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()

    assert _signature_valid(secret, payload, f"sha256={digest}")
    assert not _signature_valid(secret, payload, "sha256=" + "0" * 64)
    assert not _signature_valid(secret, payload, digest)


def test_check_webhook_updates_only_matching_pr_head_sha():
    task = Task(
        repository_id="repo-id",
        description="Test task",
        pull_request_number=42,
        pull_request_commit_sha="a" * 40,
    )
    payload = {
        "action": "completed",
        "check_suite": {"head_sha": "a" * 40, "conclusion": "success"},
    }

    _apply_event(task, "check_suite", payload)

    assert task.pull_request_checks_state == "success"
    assert task.events[-1]["step"] == "github_webhook"


def test_check_webhook_ignores_unrelated_head_sha():
    task = Task(
        repository_id="repo-id",
        description="Test task",
        pull_request_number=42,
        pull_request_commit_sha="a" * 40,
    )
    payload = {
        "action": "completed",
        "check_suite": {"head_sha": "b" * 40, "conclusion": "failure"},
    }

    _apply_event(task, "check_suite", payload)

    assert task.pull_request_checks_state is None
    assert not task.events


def test_auth_settings_require_persistence_and_strong_jwt_secret():
    with pytest.raises(ValueError, match="PERSISTENCE_ENABLED"):
        Settings(auth_required=True, persistence_enabled=False)
    with pytest.raises(ValueError, match="32 characters"):
        Settings(auth_required=True, persistence_enabled=True, auth_jwt_secret="short")


def test_jwt_verification_checks_issuer_audience_and_expiry(monkeypatch):
    from app.security import verify_access_token

    monkeypatch.setattr(settings, "auth_jwt_secret", "x" * 48)
    claims = {
        "sub": "1234",
        "iss": settings.auth_jwt_issuer,
        "aud": settings.auth_jwt_audience,
        "iat": int(time.time()),
        "exp": int(time.time()) + 3600,
    }
    token = jwt.encode(claims, settings.auth_jwt_secret, algorithm="HS256")

    assert verify_access_token(token)["sub"] == "1234"


def test_metrics_report_test_pass_and_cost():
    task = Task(
        repository_id="repo-id",
        description="Test task",
        review_approved=True,
        diff="diff",
        test_result={"passed": True},
        repair_attempts=1,
        usage_metrics={
            "input_tokens": 100,
            "output_tokens": 50,
            "total_tokens": 150,
            "estimated_cost_usd": 0.002,
        },
    )

    result = aggregate_metrics([task])

    assert result["test_runs"] == 1
    assert result["test_pass_rate"] == 1.0
    assert result["patch_success_rate"] == 1.0
    assert result["repair_attempts"] == 1
    assert result["total_tokens"] == 150
    assert result["estimated_cost_usd"] == 0.002


def test_remote_runner_requires_https_and_bearer_credentials(monkeypatch):
    monkeypatch.setattr(settings, "sandbox_remote_url", "http://runner.internal")
    monkeypatch.setattr(settings, "sandbox_remote_token", "token")
    with pytest.raises(ValueError, match="HTTPS"):
        RemoteSandboxRunner()


def test_remote_runner_rejects_unsafe_paths_before_network(monkeypatch):
    monkeypatch.setattr(settings, "sandbox_remote_url", "https://runner.example")
    monkeypatch.setattr(settings, "sandbox_remote_token", "token")
    runner = RemoteSandboxRunner()

    with pytest.raises(ValueError, match="Unsafe"):
        runner.run_tests({"../secrets.txt": "do not send"})


def test_remote_runner_sends_bounded_workspace_and_parses_artifacts(monkeypatch):
    monkeypatch.setattr(settings, "sandbox_remote_url", "https://runner.example")
    monkeypatch.setattr(settings, "sandbox_remote_token", "one-job-token")
    monkeypatch.setattr(settings, "sandbox_timeout_seconds", 30)
    calls = []

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "exit_code": 0,
                "timed_out": False,
                "duration_seconds": 1.25,
                "stdout": "1 passed",
                "stderr": "",
                "artifacts": [{
                    "filename": "report.xml",
                    "media_type": "application/xml",
                    "content_base64": base64.b64encode(b"<testsuite/>").decode(),
                }],
            }

    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs["verify"] is True
            assert kwargs["follow_redirects"] is False
            assert kwargs["trust_env"] is False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            calls.append((url, headers, json))
            return FakeResponse()

    monkeypatch.setattr("app.sandbox.remote.httpx.Client", FakeClient)
    result = RemoteSandboxRunner().run_tests({"src/main.py": "print('ok')", "tests/test_main.py": ""})

    assert result.passed
    assert result.stdout == "1 passed"
    assert result.artifacts[0]["filename"] == "report.xml"
    assert result.artifacts[0]["sha256"] == hashlib.sha256(b"<testsuite/>").hexdigest()
    assert calls[0][1]["Authorization"] == "Bearer one-job-token"
    assert calls[0][2]["limits"]["network"] == "disabled"


def test_webhook_task_match_is_scoped_to_repository(monkeypatch):
    from types import SimpleNamespace

    task = Task(repository_id="repo-a", description="Task A")
    monkeypatch.setitem(
        repositories,
        "repo-a",
        SimpleNamespace(clone_url="https://github.com/example/alpha"),
    )

    assert _matches_task_repository(
        task, {"repository": {"full_name": "example/alpha"}}
    )
    assert not _matches_task_repository(
        task, {"repository": {"full_name": "example/beta"}}
    )
    assert not _matches_task_repository(task, {})
