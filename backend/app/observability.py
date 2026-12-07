"""Optional Langfuse tracing and bounded token/cost collection."""
from __future__ import annotations

from app.core.config import settings

try:
    from langchain_core.callbacks import BaseCallbackHandler
except ImportError:  # pragma: no cover - packaging guard
    BaseCallbackHandler = object


class UsageCollector(BaseCallbackHandler):
    def __init__(self) -> None:
        self.input_tokens = 0
        self.output_tokens = 0
        self.model = settings.openai_model

    def on_llm_end(self, response, **kwargs) -> None:
        usage = {}
        if getattr(response, "llm_output", None):
            usage = response.llm_output.get("token_usage") or {}
        for generation_list in getattr(response, "generations", []) or []:
            for generation in generation_list:
                message = getattr(generation, "message", None)
                metadata = getattr(message, "usage_metadata", None) or {}
                if metadata:
                    usage = {
                        "prompt_tokens": metadata.get("input_tokens", 0),
                        "completion_tokens": metadata.get("output_tokens", 0),
                    }
        self.input_tokens += int(usage.get("prompt_tokens", usage.get("input_tokens", 0)) or 0)
        self.output_tokens += int(usage.get("completion_tokens", usage.get("output_tokens", 0)) or 0)

    def as_dict(self) -> dict:
        total = self.input_tokens + self.output_tokens
        estimated_cost = (
            self.input_tokens * settings.input_cost_usd_per_million
            + self.output_tokens * settings.output_cost_usd_per_million
        ) / 1_000_000
        return {
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": total,
            "estimated_cost_usd": round(estimated_cost, 8),
        }


def build_callbacks():
    usage = UsageCollector()
    callbacks = [usage]
    if settings.langfuse_public_key and settings.langfuse_secret_key:
        try:
            from langfuse.langchain import CallbackHandler
        except ImportError as exc:
            raise RuntimeError("Langfuse keys are set but the Langfuse SDK is not installed") from exc
        callbacks.append(CallbackHandler(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        ))
    return callbacks, usage


def flush_callbacks(callbacks) -> None:
    for callback in callbacks:
        flush = getattr(callback, "flush", None)
        if callable(flush):
            flush()
