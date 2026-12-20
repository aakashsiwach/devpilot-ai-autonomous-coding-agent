import pytest

from app.agents import nodes
from app.agents.schemas import ReviewOutput
from app.core.config import Settings, settings


def test_independent_reviewer_configuration_requires_its_own_endpoint_and_key():
    with pytest.raises(ValueError, match="REVIEWER_API_KEY"):
        Settings(reviewer_enabled=True, reviewer_base_url="https://reviewer.example/v1")

    with pytest.raises(ValueError, match="REVIEWER_BASE_URL"):
        Settings(reviewer_enabled=True, reviewer_api_key="reviewer-secret")

    with pytest.raises(ValueError, match="different endpoint"):
        Settings(
            reviewer_enabled=True,
            reviewer_api_key="reviewer-secret",
            reviewer_base_url="https://api.openai.com/v1",
        )

    with pytest.raises(ValueError, match="separate API credential"):
        Settings(
            reviewer_enabled=True,
            openai_api_key="shared-secret",
            reviewer_api_key="shared-secret",
            reviewer_base_url="https://reviewer.example/v1",
        )


def test_independent_reviewer_uses_a_distinct_https_provider(monkeypatch):
    captured = {}
    monkeypatch.setattr(settings, "reviewer_enabled", True)
    monkeypatch.setattr(settings, "openai_api_key", "generator-secret")
    monkeypatch.setattr(settings, "openai_base_url", None)
    monkeypatch.setattr(settings, "reviewer_api_key", "reviewer-secret")
    monkeypatch.setattr(settings, "reviewer_base_url", "https://reviewer.example/v1")
    monkeypatch.setattr(settings, "reviewer_model", "review-model-v2")

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr("app.agents.llm.ChatOpenAI", FakeChatOpenAI)

    from app.agents.llm import get_reviewer_model

    get_reviewer_model()

    assert captured["model"] == "review-model-v2"
    assert captured["api_key"] == "reviewer-secret"
    assert captured["base_url"] == "https://reviewer.example/v1"
    assert captured["temperature"] == 0


def test_review_node_routes_to_independent_reviewer_and_reports_mode(monkeypatch):
    monkeypatch.setattr(settings, "reviewer_enabled", True)
    monkeypatch.setattr(settings, "reviewer_model", "review-model-v2")
    calls = []

    def fake_invoke(schema, prompt, payload, *, independent_reviewer=False):
        calls.append(independent_reviewer)
        return ReviewOutput(
            approved=True,
            findings=[],
            summary="Independent review approves the patch.",
            revision_instructions="",
        )

    monkeypatch.setattr(nodes, "_invoke_structured", fake_invoke)
    result = nodes.review_patch({
        "task": "Fix a validation issue",
        "diff": "--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-old\n+new\n",
        "source_files": {"app.py": "old\n"},
        "changes": {"app.py": "new\n"},
        "review_approved": False,
    })

    assert calls == [True]
    assert result["review_approved"] is True
    assert result["review"]["review_mode"] == "independent"
    assert result["review"]["review_model"] == "review-model-v2"


def test_independent_reviewer_failure_does_not_fall_back_to_generator(monkeypatch):
    monkeypatch.setattr(settings, "reviewer_enabled", True)
    monkeypatch.setattr(
        nodes,
        "get_reviewer_model",
        lambda: (_ for _ in ()).throw(RuntimeError("review endpoint unavailable")),
    )
    monkeypatch.setattr(
        nodes,
        "get_chat_model",
        lambda: (_ for _ in ()).throw(AssertionError("must not use generator as reviewer")),
    )

    # Exercise the structured-call routing boundary directly. The reviewer error propagates
    # to review_patch, which fails closed without a fallback call to the generator.
    monkeypatch.setattr(
        nodes,
        "_invoke_structured",
        lambda schema, prompt, payload, *, independent_reviewer=False: (
            nodes.get_reviewer_model().with_structured_output(schema).invoke([])
            if independent_reviewer else nodes.get_chat_model().with_structured_output(schema).invoke([])
        ),
    )
    result = nodes.review_patch({
        "task": "Fix a validation issue",
        "diff": "--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-old\n+new\n",
        "source_files": {"app.py": "old\n"},
        "changes": {"app.py": "new\n"},
    })

    assert result["review_approved"] is False
    assert any("review endpoint unavailable" in error for error in result["errors"])
