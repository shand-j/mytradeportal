"""Tests for the photo-observation (vision captioning) step."""

from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from app import config as generation_config
from app.rag.generation import _build_user_prompt, generate_quote_from_prompt
from app.rag.ovhcloud import PhotoBatchNotAllowedError, is_ovhcloud_endpoint
from app.rag.vision import ImageRef, build_data_url, caption_images, observe_images
from app.schemas import QuoteRead


@pytest.fixture(autouse=True)
def _approved_test_vision_route(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(generation_config.settings, "llm_vision_processing_region", "uk_eu")
    monkeypatch.setattr(
        generation_config.settings, "llm_vision_api_base", "https://eu-ai.example.com/v1"
    )
    monkeypatch.setattr(generation_config.settings, "llm_vision_model", "openai/kimi-k3.1-pro")
    monkeypatch.setattr(generation_config.settings, "llm_vision_reasoning_effort", "high")


def _mock_vision_response(content: str) -> MagicMock:
    mock_response = MagicMock()
    mock_response.choices = [MagicMock(message=MagicMock(content=content))]
    return mock_response


def test_build_data_url_inlines_bytes() -> None:
    data_url = build_data_url(b"\xff\xd8\xff", "image/jpeg")
    assert data_url is not None
    assert data_url.startswith("data:image/jpeg;base64,")


def test_build_data_url_rejects_empty_and_oversized() -> None:
    assert build_data_url(b"", "image/jpeg") is None
    assert build_data_url(b"x" * (8 * 1024 * 1024 + 1), "image/jpeg") is None


@pytest.mark.asyncio
async def test_caption_images_sends_photo_to_vision_model() -> None:
    mock_response = _mock_vision_response(
        "The photo shows an old consumer unit with rewireable fuses and no RCD protection."
    )
    with patch("app.rag.vision.acompletion", new=AsyncMock(return_value=mock_response)) as call:
        generation_config.settings.llm_api_key = ""
        generation_config.settings.openai_api_key = "sk-test"
        observations = await caption_images(
            [ImageRef(url="https://example.com/photos/consumer-unit.jpg")]
        )

    assert observations == [
        "The photo shows an old consumer unit with rewireable fuses and no RCD protection."
    ]
    kwargs = call.call_args.kwargs
    assert kwargs["model"] == "openai/kimi-k3.1-pro"
    assert kwargs["reasoning_effort"] == "high"
    assert kwargs["api_base"] == "https://eu-ai.example.com/v1"
    content = kwargs["messages"][0]["content"]
    assert content[0]["type"] == "text"
    assert content[1] == {
        "type": "image_url",
        "image_url": {"url": "https://example.com/photos/consumer-unit.jpg"},
    }


@pytest.mark.asyncio
async def test_caption_images_fail_open_on_provider_error() -> None:
    with patch("app.rag.vision.acompletion", new=AsyncMock(side_effect=RuntimeError("down"))):
        generation_config.settings.openai_api_key = "sk-test"
        observations = await caption_images([ImageRef(url="https://example.com/photo.jpg")])

    assert observations == []


@pytest.mark.asyncio
async def test_caption_images_without_api_key_returns_empty() -> None:
    generation_config.settings.llm_api_key = ""
    generation_config.settings.openai_api_key = ""
    try:
        observations = await caption_images([ImageRef(url="https://example.com/photo.jpg")])
    finally:
        generation_config.settings.openai_api_key = "sk-test"
    assert observations == []


def test_build_user_prompt_renders_image_observations() -> None:
    prompt = _build_user_prompt(
        "Replace the consumer unit",
        None,
        [],
        {},
        image_observations=["The photo shows a rewireable-fuse consumer unit."],
    )
    assert "Observations from customer photos" in prompt
    assert "- The photo shows a rewireable-fuse consumer unit." in prompt


def test_build_user_prompt_omits_observations_section_when_none() -> None:
    prompt = _build_user_prompt("Replace the consumer unit", None, [], {})
    assert "Observations from customer photos" not in prompt


@pytest.mark.asyncio
async def test_generate_quote_from_prompt_conditions_on_image_observations() -> None:
    mock_response = MagicMock()
    mock_response.choices = [
        MagicMock(message=MagicMock(content='{"line_items": [], "notes": ""}'))
    ]

    with patch("app.rag.generation.acompletion", new=AsyncMock(return_value=mock_response)) as call:
        generation_config.settings.openai_api_key = "sk-test"
        await generate_quote_from_prompt(
            job_description="Fuse board keeps tripping",
            cost_items=[],
            tenant_settings={},
            knowledge_chunks=[],
            image_observations=["The photo shows a rewireable-fuse consumer unit."],
        )

    user_prompt = call.call_args.kwargs["messages"][1]["content"]
    assert "Observations from customer photos" in user_prompt
    assert "rewireable-fuse consumer unit" in user_prompt


def _quote_payload(extra_data: dict[str, Any]) -> dict[str, Any]:
    tenant_id = uuid4()
    return {
        "id": uuid4(),
        "tenant_id": tenant_id,
        "contact_id": uuid4(),
        "title": "Consumer unit upgrade",
        "description": None,
        "status": "draft",
        "subtotal": "100.00",
        "vat_rate": "0.20",
        "vat_amount": "20.00",
        "total": "120.00",
        "valid_until": None,
        "approved_at": None,
        "sent_at": None,
        "line_items": [],
        "bill_of_quantities": None,
        "quote_request_id": None,
        "created_at": datetime(2026, 9, 18, 10, 0, 0),
        "updated_at": datetime(2026, 9, 18, 10, 0, 0),
        "contact": {
            "id": uuid4(),
            "tenant_id": tenant_id,
            "name": "Lead Owner",
            "email": None,
            "phone": None,
            "address": None,
            "postcode": None,
            "notes": None,
            "created_at": datetime(2026, 9, 18, 10, 0, 0),
            "updated_at": datetime(2026, 9, 18, 10, 0, 0),
        },
        "extra_data": extra_data,
    }


def test_quote_read_exposes_ai_observations() -> None:
    quote = QuoteRead.model_validate(
        _quote_payload(
            {"rag": {"observations": ["The photo shows a rewireable-fuse consumer unit."]}}
        )
    )
    assert quote.ai_observations == ["The photo shows a rewireable-fuse consumer unit."]


def test_quote_read_ai_observations_default_empty() -> None:
    quote = QuoteRead.model_validate(_quote_payload({"rag": {"confidence": 0.5}}))
    assert quote.ai_observations == []


@pytest.mark.asyncio
async def test_caption_images_blocks_moonshot_before_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        generation_config.settings, "llm_vision_api_base", "https://api.moonshot.ai/v1"
    )
    with patch("app.rag.vision.acompletion", new=AsyncMock()) as call:
        generation_config.settings.openai_api_key = "sk-test"
        observations = await caption_images([ImageRef(url="data:image/jpeg;base64,AAAA")])
    assert observations == []
    call.assert_not_awaited()


@pytest.mark.asyncio
async def test_caption_images_drops_truncated_observation() -> None:
    response = _mock_vision_response("Incomplete")
    response.choices[0].finish_reason = "length"
    with patch("app.rag.vision.acompletion", new=AsyncMock(return_value=response)):
        generation_config.settings.openai_api_key = "sk-test"
        observations = await caption_images([ImageRef(url="data:image/jpeg;base64,AAAA")])
    assert observations == []


@pytest.mark.asyncio
async def test_caption_images_rejects_batch_mode() -> None:
    with pytest.raises(PhotoBatchNotAllowedError):
        await caption_images([], batch=True)


def test_is_ovhcloud_endpoint_recognises_ovh_host() -> None:
    assert is_ovhcloud_endpoint("https://qwen.example.endpoints.ai.cloud.ovh.net/api/openai/v1")
    assert not is_ovhcloud_endpoint("https://api.moonshot.ai/v1")
    assert not is_ovhcloud_endpoint("")


@pytest.fixture
def _ovh_vision_route(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure OVHcloud as the active photo-AI route and clear generic vision overrides."""
    monkeypatch.setattr(generation_config.settings, "llm_vision_api_base", "")
    monkeypatch.setattr(generation_config.settings, "llm_vision_api_key", "")
    monkeypatch.setattr(generation_config.settings, "llm_vision_model", "")
    monkeypatch.setattr(
        generation_config.settings,
        "ovhcloud_ai_endpoint_url",
        "https://qwen.gra.endpoints.ai.cloud.ovh.net/api/openai/v1",
    )
    monkeypatch.setattr(generation_config.settings, "ovhcloud_ai_endpoint_token", "ovh-token")
    monkeypatch.setattr(
        generation_config.settings, "ovhcloud_vision_model", "Qwen/Qwen2.5-VL-7B-Instruct"
    )
    monkeypatch.setattr(generation_config.settings, "ovhcloud_vision_timeout_seconds", 60)
    monkeypatch.setattr(generation_config.settings, "ovhcloud_vision_max_retries", 2)


@pytest.mark.asyncio
async def test_caption_images_routes_to_ovhcloud_when_configured(
    _ovh_vision_route: None,
) -> None:
    mock_response = _mock_vision_response("OVH observation")
    with patch("app.rag.vision.acompletion", new=AsyncMock(return_value=mock_response)) as call:
        observations = await caption_images([ImageRef(url="data:image/jpeg;base64,AAAA")])

    assert observations == ["OVH observation"]
    kwargs = call.call_args.kwargs
    assert kwargs["model"] == "Qwen/Qwen2.5-VL-7B-Instruct"
    assert kwargs["api_base"] == "https://qwen.gra.endpoints.ai.cloud.ovh.net/api/openai/v1"
    assert kwargs["api_key"] == "ovh-token"
    assert kwargs["timeout"] == 60
    assert kwargs["num_retries"] == 2


@pytest.mark.asyncio
async def test_caption_images_ovhcloud_fail_open(_ovh_vision_route: None) -> None:
    with patch("app.rag.vision.acompletion", new=AsyncMock(side_effect=RuntimeError("OVH down"))):
        observations = await caption_images([ImageRef(url="data:image/jpeg;base64,AAAA")])
    assert observations == []


@pytest.mark.asyncio
async def test_caption_images_ovhcloud_skips_without_uk_eu_region(
    _ovh_vision_route: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(generation_config.settings, "llm_vision_processing_region", "")
    with patch("app.rag.vision.acompletion", new=AsyncMock()) as call:
        observations = await caption_images([ImageRef(url="data:image/jpeg;base64,AAAA")])
    assert observations == []
    call.assert_not_awaited()


@pytest.mark.asyncio
async def test_caption_images_sends_one_call_per_image(_ovh_vision_route: None) -> None:
    mock_response = _mock_vision_response("observation")
    with patch("app.rag.vision.acompletion", new=AsyncMock(return_value=mock_response)) as call:
        observations = await caption_images(
            [
                ImageRef(url="data:image/jpeg;base64,AAAA"),
                ImageRef(url="data:image/jpeg;base64,BBBB"),
            ]
        )
    assert len(observations) == 2
    assert call.await_count == 2
    # Each call carries exactly one image.
    for kwargs in call.call_args_list:
        image_blocks = [
            block
            for block in kwargs.kwargs["messages"][0]["content"]
            if block.get("type") == "image_url"
        ]
        assert len(image_blocks) == 1


@pytest.mark.asyncio
async def test_observe_images_returns_structured_observations() -> None:
    structured = (
        '{"summary": "Old consumer unit with rewireable fuses", '
        '"equipment": "consumer unit", "condition": "aged", '
        '"safety_notes": "no RCD", "confidence": "high"}'
    )
    with patch(
        "app.rag.vision.acompletion", new=AsyncMock(return_value=_mock_vision_response(structured))
    ):
        generation_config.settings.openai_api_key = "sk-test"
        observations = await observe_images([ImageRef(url="data:image/jpeg;base64,AAAA")])

    assert len(observations) == 1
    assert observations[0].summary == "Old consumer unit with rewireable fuses"
    assert observations[0].equipment == "consumer unit"
    assert observations[0].confidence == "high"


@pytest.mark.asyncio
async def test_caption_images_formats_structured_observations() -> None:
    structured = (
        '{"summary": "Old consumer unit", "equipment": "consumer unit", '
        '"condition": "aged", "safety_notes": "none", "confidence": "medium"}'
    )
    with patch(
        "app.rag.vision.acompletion", new=AsyncMock(return_value=_mock_vision_response(structured))
    ):
        generation_config.settings.openai_api_key = "sk-test"
        texts = await caption_images([ImageRef(url="data:image/jpeg;base64,AAAA")])

    assert len(texts) == 1
    assert "Old consumer unit" in texts[0]
    assert "Equipment: consumer unit" in texts[0]


def test_redact_observations_strips_identifiers() -> None:
    from app.rag.vision import PhotoObservation, redact_observations

    observations = [
        PhotoObservation(
            summary="The customer john@example.com lives at 12 High Street",
            equipment="meter",
            condition="good",
        )
    ]
    redacted = redact_observations(observations, ["john@example.com", "12 High Street"])
    assert "[redacted]" in redacted[0].summary
    assert "john@example.com" not in redacted[0].summary
    assert "12 High Street" not in redacted[0].summary
    assert redacted[0].equipment == "meter"


@pytest.mark.asyncio
async def test_diagnose_faults_parses_structured_json() -> None:
    from app.rag.vision import DiagnosticDraft, diagnose_faults

    payload = (
        '{"summary": "Photo shows a blown fuse carrier", '
        '"suggestions": ["Check fuse rating", "Inspect for overload"], '
        '"safety_notes": "Isolate before opening", "confidence": "medium"}'
    )
    with patch(
        "app.rag.vision.acompletion", new=AsyncMock(return_value=_mock_vision_response(payload))
    ):
        generation_config.settings.openai_api_key = "sk-test"
        draft = await diagnose_faults([ImageRef(url="data:image/jpeg;base64,AAAA")])

    assert isinstance(draft, DiagnosticDraft)
    assert "blown fuse carrier" in draft.summary
    assert len(draft.suggestions) == 2
    assert draft.confidence == "medium"


@pytest.mark.asyncio
async def test_transcribe_test_results_parses_structured_json() -> None:
    from app.rag.vision import TestResultTranscript, transcribe_test_results

    payload = (
        '{"summary": "RCD test sheet", '
        '"readings": [{"label": "RCD trip time", "value": "18", "unit": "ms"}], '
        '"safety_notes": "none", "confidence": "high"}'
    )
    with patch(
        "app.rag.vision.acompletion", new=AsyncMock(return_value=_mock_vision_response(payload))
    ):
        generation_config.settings.openai_api_key = "sk-test"
        transcript = await transcribe_test_results([ImageRef(url="data:image/jpeg;base64,AAAA")])

    assert isinstance(transcript, TestResultTranscript)
    assert transcript.readings == [{"label": "RCD trip time", "value": "18", "unit": "ms"}]
    assert transcript.confidence == "high"


@pytest.mark.asyncio
async def test_diagnose_faults_fail_open_when_unconfigured() -> None:
    from app.rag.vision import diagnose_faults

    generation_config.settings.openai_api_key = ""
    generation_config.settings.llm_api_key = ""
    draft = await diagnose_faults([ImageRef(url="data:image/jpeg;base64,AAAA")])
    assert draft.summary == "Vision route unavailable"
