"""AI cost, response-integrity and customer-data boundary tests."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from app import config
from app.ai_pricing import estimate_cost
from app.ai_telemetry import AiCallContext, AiCallTracker
from app.llm_privacy import (
    direct_identifiers,
    redact_customer_text,
    vision_processing_allowed,
)
from app.rag.errors import LLM_TRUNCATED, LLMProviderError
from app.rag.generation import (
    _extract_usage,
    generate_followup,
    generate_quote_from_prompt,
    summarise_forwarded_messages,
)
from app.rag.response import reasoning_kwargs, response_content


def completion(content: str, finish_reason: str = "stop") -> Any:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish_reason)
        ],
        usage=SimpleNamespace(
            prompt_tokens=100,
            completion_tokens=30,
            prompt_tokens_details=None,
            completion_tokens_details=SimpleNamespace(reasoning_tokens=12),
        ),
    )


def test_response_guard_rejects_truncated_and_missing_completions() -> None:
    assert response_content(completion("done")) == "done"
    for reason in ("length", "max_tokens"):
        with pytest.raises(LLMProviderError) as caught:
            response_content(completion('{"line_items": [', reason))
        assert caught.value.code == LLM_TRUNCATED
    with pytest.raises(LLMProviderError):
        response_content(SimpleNamespace(choices=[]))


def test_reasoning_field_is_k3_only() -> None:
    assert reasoning_kwargs("openai/kimi-k3.2-flash", "low") == {"reasoning_effort": "low"}
    assert reasoning_kwargs("moonshotai/Kimi-K3.1-Pro", "high") == {"reasoning_effort": "high"}
    assert reasoning_kwargs("openai/kimi-k2.6", "low") == {}
    assert reasoning_kwargs("gpt-4o-mini", "low") == {}


def test_usage_exposes_reasoning_tokens() -> None:
    usage = _extract_usage(completion("done"))
    assert usage is not None
    assert usage["reasoning_tokens"] == 12
    assert usage["completion_tokens"] == 30


def test_current_k3_price_lists_include_cached_input() -> None:
    assert estimate_cost("openai/kimi-k3.1-pro", 1000, 1000, 1000) == Decimal("0.012200")
    assert estimate_cost("kimi-k3.1-pro-highspeed", 1000, 1000) == Decimal("0.024000")
    assert estimate_cost("openai/kimi-k3.2-flash", 1000, 1000, 1000) == Decimal("0.001506")
    assert estimate_cost("openai/kimi-k3.2-flash", 1000, 0, at_date=date(2026, 1, 1)) == Decimal(
        "0.000300"
    )


def test_photo_processing_requires_non_moonshot_uk_eea_route() -> None:
    assert not vision_processing_allowed("", "uk_eu")
    assert not vision_processing_allowed("https://eu-ai.example.com/v1", "")
    assert not vision_processing_allowed("https://api.moonshot.ai/v1", "uk_eu")
    assert vision_processing_allowed("https://eu-ai.example.com/v1", "uk_eu")


def test_text_redaction_removes_known_and_common_uk_identifiers() -> None:
    text = (
        "Alice Example lives at 12 Circuit Road, Stockport SK8 3NJ. "
        "Email alice@example.com or call 07700 900111. Replace the 32A RCBO."
    )
    identifiers = direct_identifiers(
        {"contact": {"name": "Alice Example"}},
        SimpleNamespace(address="12 Circuit Road"),
    )
    redacted = redact_customer_text(text, identifiers)
    for value in (
        "Alice Example",
        "12 Circuit Road",
        "SK8 3NJ",
        "alice@example.com",
        "07700 900111",
    ):
        assert value not in redacted
    assert "32A RCBO" in redacted


async def test_followup_uses_flash_low_reasoning_and_redacts_prompt() -> None:
    response = completion('{"confidence": 80, "message": "Thank you", "complete": true}')
    with (
        patch("app.rag.generation.acompletion", new=AsyncMock(return_value=response)) as call,
        patch.object(config.settings, "llm_followup_model", "openai/kimi-k3.2-flash"),
        patch.object(config.settings, "llm_api_key", "test-key"),
        patch.object(config.settings, "llm_api_base", "https://api.moonshot.ai/v1"),
        patch.object(config.settings, "llm_chat_reasoning_effort", "low"),
    ):
        result = await generate_followup(
            "Consumer unit with 8 circuits for alice@example.com at SK8 3NJ",
            [],
            privacy_identifiers=["Alice Example"],
        )
    assert result["complete"] is True
    assert call.await_args is not None
    kwargs = call.await_args.kwargs
    assert kwargs["model"] == "openai/kimi-k3.2-flash"
    assert kwargs["reasoning_effort"] == "low"
    prompt = kwargs["messages"][1]["content"]
    assert "alice@example.com" not in prompt
    assert "SK8 3NJ" not in prompt


async def test_quote_rejects_truncated_json_and_uses_flagship_high() -> None:
    response = completion('{"line_items": [', "length")
    with (
        patch("app.rag.generation.acompletion", new=AsyncMock(return_value=response)) as call,
        patch.object(config.settings, "llm_model", "openai/kimi-k3.1-pro"),
        patch.object(config.settings, "llm_api_key", "test-key"),
        patch.object(config.settings, "llm_reasoning_effort", "high"),
        pytest.raises(LLMProviderError) as caught,
    ):
        await generate_quote_from_prompt(
            "Replace Alice Example's consumer unit at SK8 3NJ",
            [],
            {},
            knowledge_chunks=[],
            privacy_identifiers=["Alice Example"],
        )
    assert caught.value.code == LLM_TRUNCATED
    assert call.await_args is not None
    kwargs = call.await_args.kwargs
    assert kwargs["reasoning_effort"] == "high"
    assert "Alice Example" not in kwargs["messages"][1]["content"]
    assert "SK8 3NJ" not in kwargs["messages"][1]["content"]


async def test_forwarded_message_summary_uses_low_extraction_effort() -> None:
    response = completion("Replace the consumer unit and test the installation.")
    with (
        patch("app.rag.generation.acompletion", new=AsyncMock(return_value=response)) as call,
        patch.object(config.settings, "llm_followup_model", "openai/kimi-k3.2-flash"),
        patch.object(config.settings, "llm_api_key", "test-key"),
        patch.object(config.settings, "llm_api_base", "https://api.moonshot.ai/v1"),
        patch.object(config.settings, "llm_extraction_reasoning_effort", "low"),
    ):
        summary = await summarise_forwarded_messages(
            ["Alice Example needs a new consumer unit. Call 07700 900111."],
            privacy_identifiers=["Alice Example"],
        )
    assert summary.startswith("Replace the consumer unit")
    assert call.await_args is not None
    kwargs = call.await_args.kwargs
    assert kwargs["reasoning_effort"] == "low"
    prompt = kwargs["messages"][1]["content"]
    assert "Alice Example" not in prompt
    assert "07700 900111" not in prompt


async def test_tracker_persists_reasoning_token_count() -> None:
    with patch("app.ai_telemetry.record_ai_event", new=AsyncMock()) as record:
        tracker = AiCallTracker(AiCallContext(feature="quote_draft"), model="kimi-k3.2-flash")
        async with tracker:
            tracker.set_usage(_extract_usage(completion("done")))
    assert record.await_args is not None
    assert record.await_args.kwargs["raw_payload"]["reasoning_tokens"] == 12
