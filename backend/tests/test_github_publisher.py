from app.integrations.github import GitHubService


BASE = "a" * 40


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.is_error = status_code >= 400
        self.text = str(payload)
        self.content = b"{}" if payload is not None else b""

    def json(self):
        return self._payload


class FakeClient:
    def __init__(self, moved=False):
        self.calls = []
        self.moved = moved

    def request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if method == "GET" and path.endswith("/repos/example/project"):
            return FakeResponse({"permissions": {"push": True}})
        if method == "GET" and path.endswith("/branches/main/protection"):
            return FakeResponse({"required_status_checks": {}}, status_code=404)
        if method == "GET" and path.endswith("/commits/main"):
            return FakeResponse({"sha": "b" * 40 if self.moved else BASE})
        if method == "GET" and path.endswith(f"/git/commits/{BASE}"):
            return FakeResponse({"tree": {"sha": "c" * 40}})
        if method == "POST" and path.endswith("/git/blobs"):
            return FakeResponse({"sha": "d" * 40})
        if method == "POST" and path.endswith("/git/trees"):
            return FakeResponse({"sha": "e" * 40})
        if method == "POST" and path.endswith("/git/commits"):
            return FakeResponse({"sha": "f" * 40})
        if method == "GET" and "/git/ref/heads/" in path:
            return FakeResponse({"message": "Not Found"}, status_code=404)
        if method == "POST" and path.endswith("/git/refs"):
            return FakeResponse({})
        if method == "GET" and path.endswith("/pulls"):
            return FakeResponse([])
        if method == "POST" and path.endswith("/pulls"):
            return FakeResponse({
                "html_url": "https://github.com/example/project/pull/42",
                "number": 42,
            })
        raise AssertionError(f"Unexpected GitHub request: {method} {path}")

    def close(self):
        pass


def service_with_fake_client(client):
    service = GitHubService.__new__(GitHubService)
    service.client = client
    return service


def test_publisher_creates_task_branch_commit_and_draft_pr():
    client = FakeClient()
    service = service_with_fake_client(client)
    result = service.publish_changes(
        repository="example/project",
        base_branch="main",
        base_commit_sha=BASE,
        task_id="12345678-abcd-1234-abcd-123456789012",
        title="Fix token validation",
        body="Validated by DevPilot",
        changes={"app/auth.py": "def is_valid(token):\n    return bool(token)\n"},
    )

    assert result.pull_request_number == 42
    assert result.pull_request_url.endswith("/pull/42")
    assert result.branch == "devpilot/task-12345678abcd"
    assert result.branch_protection_state == "not_detected"
    assert any(call[0] == "POST" and call[1].endswith("/git/refs") for call in client.calls)
    pr_call = next(call for call in client.calls if call[0] == "POST" and call[1].endswith("/pulls"))
    assert pr_call[2]["json"]["draft"] is True
    assert pr_call[2]["json"]["base"] == "main"


def test_publisher_refuses_to_write_if_base_branch_moved():
    client = FakeClient(moved=True)
    service = service_with_fake_client(client)

    try:
        service.publish_changes(
            repository="example/project",
            base_branch="main",
            base_commit_sha=BASE,
            task_id="12345678-abcd-1234-abcd-123456789012",
            title="Fix",
            body="",
            changes={"app/auth.py": "pass\n"},
        )
    except RuntimeError as exc:
        assert "base branch moved" in str(exc)
    else:
        raise AssertionError("Expected stale base branch refusal")

    assert not any(method == "POST" for method, _, _ in client.calls)


def test_publisher_rejects_unsafe_paths_before_network_calls():
    client = FakeClient()
    service = service_with_fake_client(client)

    try:
        service.publish_changes(
            repository="example/project",
            base_branch="main",
            base_commit_sha=BASE,
            task_id="12345678-abcd-1234-abcd-123456789012",
            title="Fix",
            body="",
            changes={"../outside.py": "pass\n"},
        )
    except ValueError as exc:
        assert "Unsafe" in str(exc)
    else:
        raise AssertionError("Expected unsafe path refusal")

    assert client.calls == []
