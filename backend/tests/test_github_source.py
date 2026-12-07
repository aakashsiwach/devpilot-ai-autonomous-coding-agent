import pytest

from app.integrations.github_source import parse_github_url


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/openai/openai", "openai/openai"),
        ("https://github.com/aakashsiwach/devpilot-ai.git", "aakashsiwach/devpilot-ai"),
    ],
)
def test_parse_github_url(url: str, expected: str):
    assert parse_github_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/openai/openai",
        "https://example.com/openai/openai",
        "https://github.com/openai",
        "https://github.com/openai/openai/issues/1",
        "https://user:pass@github.com/openai/openai",
    ],
)
def test_rejects_non_repository_urls(url: str):
    with pytest.raises(ValueError):
        parse_github_url(url)
