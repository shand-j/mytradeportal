"""Provider-response safety shared by every non-streaming LLM route."""

from __future__ import annotations

from typing import Any

from app.rag.errors import LLM_TRUNCATED, LLM_UNAVAILABLE, LLMProviderError


def response_content(response: Any) -> str:
    """Return final text or fail explicitly for missing/truncated completions."""
    choices = getattr(response, "choices", None) or []
    if not choices:
        raise LLMProviderError(LLM_UNAVAILABLE, "Provider returned no completion choices")
    finish_reason = getattr(choices[0], "finish_reason", None)
    if finish_reason in {"length", "max_tokens"}:
        raise LLMProviderError(
            LLM_TRUNCATED,
            f"Provider truncated the completion with finish_reason={finish_reason}",
        )
    content = getattr(getattr(choices[0], "message", None), "content", None)
    return content if isinstance(content, str) else ""


def reasoning_kwargs(model: str, effort: str) -> dict[str, str]:
    """Pass effort only to K3 models; K2 and other providers reject this field."""
    return {"reasoning_effort": effort} if "kimi-k3" in model.lower() else {}
