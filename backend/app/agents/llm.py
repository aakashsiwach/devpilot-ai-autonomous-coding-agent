"""Centralized construction of the generation and independent review models."""
from langchain_openai import ChatOpenAI

from app.core.config import settings


def get_chat_model() -> ChatOpenAI:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is required to run the coding agent")
    arguments = {
        "model": settings.openai_model,
        "api_key": settings.openai_api_key,
        "temperature": 0,
        "timeout": 90,
        "max_retries": 2,
    }
    if settings.openai_base_url:
        arguments["base_url"] = settings.openai_base_url
    return ChatOpenAI(**arguments)


def get_reviewer_model() -> ChatOpenAI:
    """Return the separately hosted reviewer; never falls back to the generator."""
    if not settings.reviewer_enabled:
        raise RuntimeError("Independent reviewer is disabled")
    if not settings.reviewer_api_key or not settings.reviewer_base_url:
        raise RuntimeError("Independent reviewer credentials and endpoint are required")
    if not settings.reviewer_base_url.startswith("https://"):
        raise RuntimeError("Independent reviewer endpoint must use HTTPS")
    primary_url = (settings.openai_base_url or "https://api.openai.com/v1").rstrip("/")
    if settings.reviewer_base_url.rstrip("/") == primary_url:
        raise RuntimeError("Independent reviewer endpoint must differ from the generator endpoint")
    if settings.openai_api_key and settings.reviewer_api_key == settings.openai_api_key:
        raise RuntimeError("Independent reviewer must use a separate API credential")
    return ChatOpenAI(
        model=settings.reviewer_model,
        api_key=settings.reviewer_api_key,
        base_url=settings.reviewer_base_url,
        temperature=0,
        timeout=90,
        max_retries=1,
    )
