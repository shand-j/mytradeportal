"""Photo-observation step for the AI quote pipeline.

Customer photos attached to a quote request (``MediaAsset`` rows) previously
never reached the LLM: generation was text-only, so the model's assumptions
could contradict what a photo plainly showed (e.g. assuming no RCBOs when the
photo shows a rewireable-fuse consumer unit). This module captions each image
with one vision call through the same provider-agnostic LiteLLM setup used for
quote generation and returns short factual observations, which
:func:`app.rag.generation.generate_quote_from_prompt` renders into the draft
prompt as confirmed site facts.

Everything here is fail-open: a missing key, an unreadable object or a failed
vision call logs and drops that image so quote generation proceeds exactly as
it did before photos were wired in.
"""

import base64
import json
import time
from dataclasses import dataclass
from typing import Any

import structlog
from litellm import acompletion

from app.ai_telemetry import AiCallContext, AiCallTracker
from app.config import settings
from app.llm_privacy import redact_customer_text, vision_processing_allowed
from app.rag.generation import _extract_usage, _model_allows_custom_temperature
from app.rag.ovhcloud import (
    PhotoBatchNotAllowedError,
    is_ovhcloud_configured,
    resolve_ovhcloud_vision_route,
)
from app.rag.response import reasoning_kwargs, response_content

logger = structlog.get_logger("api.rag")

# Prompt version recorded on every ai_call_events row; bump when the
# observation instructions change materially.
MEDIA_OBSERVATION_PROMPT_VERSION = "media-observation.v2"

# Bound per-quote vision cost: caption at most this many photos, and skip
# images whose base64 payload would swamp the prompt.
MAX_OBSERVED_IMAGES = 5
_MAX_IMAGE_BYTES = 8 * 1024 * 1024
# Kimi's kimi-k* reasoning models spend tokens reasoning before emitting
# content, so a tight cap can truncate the caption to empty.
_MAX_OBSERVATION_TOKENS = 2000

_OBSERVATION_INSTRUCTIONS = """You are assisting a UK electrical estimator.
Describe this customer photo in 2-4 short factual sentences covering only what
is relevant to quoting the electrical work: identify the equipment shown (for
a consumer unit, say whether it uses rewireable fuses, MCBs or RCBOs, and
whether surge protection is fitted), its visible condition, and anything that
changes the labour or materials. State only what is visible — never speculate
about anything outside the frame.

Return a JSON object with these keys:
- summary: 1-2 sentence overall description
- equipment: the main electrical equipment visible (e.g. "consumer unit with MCBs")
- condition: visible condition notes (e.g. "aged, surface rust")
- safety_notes: any visible safety concern, or "none"
- confidence: "low", "medium" or "high" depending on how clear the photo is"""

_DIAGNOSTIC_INSTRUCTIONS = """You are assisting a UK electrician doing on-site diagnostics.
Look at this job photo and suggest possible fault patterns or further checks based ONLY on what is visible. Do not make a definitive diagnosis. Return a JSON object with:
- summary: 1 sentence description of what the photo shows
- suggestions: list of 1-3 concise draft diagnostic suggestions or follow-up checks
- safety_notes: any visible safety concern, or "none"
- confidence: "low", "medium" or "high"
Label every suggestion as a draft aid for a qualified electrician to review."""

_TEST_TRANSCRIPTION_INSTRUCTIONS = """You are assisting a UK electrician transcribing an electrical test-result photo (e.g. meter display, test sheet, certificate table). Read only the values visible in the image. Return a JSON object with:
- summary: what the photo shows
- readings: list of {label, value, unit} objects for each visible reading
- safety_notes: any visible safety concern, or "none"
- confidence: "low", "medium" or "high"
Do not invent values. The electrician must confirm every reading before recording it."""


@dataclass
class ImageRef:
    """One photo resolved to a form an LLM provider can consume.

    ``url`` is either an absolute http(s) URL the provider can fetch or a
    base64 ``data:`` URL (MinIO is private-network-only, so its objects are
    read server-side and inlined by the caller).
    """

    url: str
    mime_type: str = "image/jpeg"


@dataclass
class PhotoObservation:
    """Structured observation returned by the vision model for one photo."""

    summary: str = ""
    equipment: str = ""
    condition: str = ""
    safety_notes: str = ""
    confidence: str = ""

    def to_text(self) -> str:
        """Render as a short paragraph suitable for the quote-generation prompt."""
        parts = [self.summary]
        if self.equipment:
            parts.append(f"Equipment: {self.equipment}.")
        if self.condition:
            parts.append(f"Condition: {self.condition}.")
        if self.safety_notes and self.safety_notes.lower() != "none":
            parts.append(f"Safety note: {self.safety_notes}.")
        return " ".join(parts).strip() or "No observation text available."


@dataclass
class TestResultTranscript:
    """Draft transcription of test-result values from a photo."""

    summary: str = ""
    readings: list[dict[str, str]] = None  # type: ignore[assignment]
    safety_notes: str = ""
    confidence: str = ""

    def __post_init__(self) -> None:
        if self.readings is None:
            self.readings = []


@dataclass
class DiagnosticDraft:
    """Draft diagnostic suggestions from a job photo."""

    summary: str = ""
    suggestions: list[str] = None  # type: ignore[assignment]
    safety_notes: str = ""
    confidence: str = ""

    def __post_init__(self) -> None:
        if self.suggestions is None:
            self.suggestions = []


def build_data_url(content: bytes, mime_type: str) -> str | None:
    """Inline image bytes as a base64 data URL, capped for prompt size."""
    if not content or len(content) > _MAX_IMAGE_BYTES:
        return None
    encoded = base64.b64encode(content).decode("ascii")
    return f"data:{mime_type or 'image/jpeg'};base64,{encoded}"


def _parse_observation(content: str) -> PhotoObservation:
    """Parse a structured JSON observation, falling back to plain text."""
    text = content.strip().removeprefix("```json").removesuffix("```").strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return PhotoObservation(
                summary=str(data.get("summary", "")),
                equipment=str(data.get("equipment", "")),
                condition=str(data.get("condition", "")),
                safety_notes=str(data.get("safety_notes", "")),
                confidence=str(data.get("confidence", "")),
            )
    except json.JSONDecodeError:
        pass
    return PhotoObservation(summary=text)


def _parse_diagnostic(content: str) -> DiagnosticDraft:
    """Parse a structured diagnostic draft, falling back to plain text."""
    text = content.strip().removeprefix("```json").removesuffix("```").strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            suggestions = data.get("suggestions") or []
            return DiagnosticDraft(
                summary=str(data.get("summary", "")),
                suggestions=[str(s) for s in suggestions]
                if isinstance(suggestions, list)
                else [str(suggestions)],
                safety_notes=str(data.get("safety_notes", "")),
                confidence=str(data.get("confidence", "")),
            )
    except json.JSONDecodeError:
        pass
    return DiagnosticDraft(summary=text)


def _parse_test_transcript(content: str) -> TestResultTranscript:
    """Parse a structured test-result transcription, falling back to plain text."""
    text = content.strip().removeprefix("```json").removesuffix("```").strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            readings = data.get("readings") or []
            normalised: list[dict[str, str]] = []
            if isinstance(readings, list):
                for item in readings:
                    if isinstance(item, dict):
                        normalised.append(
                            {
                                "label": str(item.get("label", "")),
                                "value": str(item.get("value", "")),
                                "unit": str(item.get("unit", "")),
                            }
                        )
            return TestResultTranscript(
                summary=str(data.get("summary", "")),
                readings=normalised,
                safety_notes=str(data.get("safety_notes", "")),
                confidence=str(data.get("confidence", "")),
            )
    except json.JSONDecodeError:
        pass
    return TestResultTranscript(summary=text)


def _resolve_vision_route(
    model: str | None,
    api_base: str | None,
    api_key: str | None,
) -> tuple[str, str, str, int | None, int | None] | None:
    """Resolve model/api_key/api_base plus OVHcloud-specific timeout/retries.

    Returns ``None`` when no usable route can be configured.
    """
    # Explicit caller overrides win over the optional OVHcloud route.
    use_ovh = is_ovhcloud_configured() and model is None and api_base is None and api_key is None
    timeout: int | None = None
    num_retries: int | None = None
    if use_ovh:
        route = resolve_ovhcloud_vision_route()
        if route is None:
            return None
        resolved_model, resolved_api_key, resolved_api_base, timeout, num_retries = route
    else:
        resolved_model = model or settings.llm_vision_model or settings.llm_model
        if api_base is None:
            resolved_api_base = settings.llm_vision_api_base or settings.llm_api_base
        else:
            resolved_api_base = api_base
        resolved_api_key = api_key or settings.resolved_llm_vision_api_key

    if not vision_processing_allowed(resolved_api_base, settings.llm_vision_processing_region):
        logger.warning("media_observation_skipped", reason="uk_eea_processing_not_configured")
        return None
    if not resolved_api_key:
        logger.warning("media_observation_skipped", reason="no_api_key")
        return None
    return resolved_model, resolved_api_key, resolved_api_base, timeout, num_retries


async def observe_images(
    images: list[ImageRef],
    *,
    model: str | None = None,
    api_base: str | None = None,
    api_key: str | None = None,
    telemetry: AiCallContext | None = None,
    batch: bool = False,
) -> list[PhotoObservation]:
    """Return structured observations for each photo; fail-open per image.

    Customer photos are processed one per API call. ``batch`` is rejected so
    photos are never submitted as a batch.
    """
    if batch:
        raise PhotoBatchNotAllowedError()

    route = _resolve_vision_route(model, api_base, api_key)
    if route is None:
        return []
    resolved_model, resolved_api_key, resolved_api_base, timeout, num_retries = route

    observations: list[PhotoObservation] = []
    for image in images[:MAX_OBSERVED_IMAGES]:
        content = await _caption_one(
            image,
            model=resolved_model,
            api_key=resolved_api_key,
            api_base=resolved_api_base,
            instructions=_OBSERVATION_INSTRUCTIONS,
            prompt_version=MEDIA_OBSERVATION_PROMPT_VERSION,
            telemetry=telemetry,
            timeout=timeout,
            num_retries=num_retries,
        )
        if content:
            observations.append(_parse_observation(content))
    if images and not observations:
        logger.warning("media_observation_all_failed", image_count=len(images))
    return observations


async def caption_images(
    images: list[ImageRef],
    *,
    model: str | None = None,
    api_base: str | None = None,
    api_key: str | None = None,
    telemetry: AiCallContext | None = None,
    batch: bool = False,
) -> list[str]:
    """Caption each photo with one vision call per image; fail-open per image.

    Returns one observation string per successfully captioned image, in input
    order, capped at ``MAX_OBSERVED_IMAGES``. An empty list means there were no
    usable photos or every call failed — callers treat that as "no photo
    evidence" and generate exactly as before.

    ``model`` / ``api_base`` / ``api_key`` mirror the override semantics of
    :func:`app.rag.generation.generate_quote_from_prompt`; the default model is
    ``llm_vision_model`` when configured, otherwise the quote pipeline's
    ``llm_model``.

    ``batch`` is always rejected: customer photos are processed in real time,
    one image per API call.
    """
    structured = await observe_images(
        images,
        model=model,
        api_base=api_base,
        api_key=api_key,
        telemetry=telemetry,
        batch=batch,
    )
    return [obs.to_text() for obs in structured]


async def diagnose_faults(
    images: list[ImageRef],
    *,
    telemetry: AiCallContext | None = None,
) -> DiagnosticDraft:
    """Return draft diagnostic suggestions for a job photo; never a diagnosis."""
    route = _resolve_vision_route(None, None, None)
    if route is None:
        return DiagnosticDraft(
            summary="Vision route unavailable",
            suggestions=["Check OVHcloud photo-AI configuration or try again later."],
        )
    resolved_model, resolved_api_key, resolved_api_base, timeout, num_retries = route
    for image in images[:1]:
        content = await _caption_one(
            image,
            model=resolved_model,
            api_key=resolved_api_key,
            api_base=resolved_api_base,
            instructions=_DIAGNOSTIC_INSTRUCTIONS,
            prompt_version="job-diagnostics.v1",
            telemetry=telemetry,
            timeout=timeout,
            num_retries=num_retries,
        )
        if content:
            return _parse_diagnostic(content)
    return DiagnosticDraft(
        summary="No usable photo observation",
        suggestions=["Attach a clearer photo and retry."],
    )


async def transcribe_test_results(
    images: list[ImageRef],
    *,
    telemetry: AiCallContext | None = None,
) -> TestResultTranscript:
    """Return a draft transcription of test-result values from a photo."""
    route = _resolve_vision_route(None, None, None)
    if route is None:
        return TestResultTranscript(
            summary="Vision route unavailable",
            readings=[{"label": "status", "value": "unavailable", "unit": ""}],
        )
    resolved_model, resolved_api_key, resolved_api_base, timeout, num_retries = route
    for image in images[:1]:
        content = await _caption_one(
            image,
            model=resolved_model,
            api_key=resolved_api_key,
            api_base=resolved_api_base,
            instructions=_TEST_TRANSCRIPTION_INSTRUCTIONS,
            prompt_version="job-test-transcription.v1",
            telemetry=telemetry,
            timeout=timeout,
            num_retries=num_retries,
        )
        if content:
            return _parse_test_transcript(content)
    return TestResultTranscript(
        summary="No usable test-result photo",
        readings=[{"label": "status", "value": "unreadable", "unit": ""}],
    )


async def _caption_one(
    image: ImageRef,
    *,
    model: str,
    api_key: str,
    api_base: str,
    instructions: str,
    prompt_version: str,
    telemetry: AiCallContext | None,
    timeout: int | None = None,
    num_retries: int | None = None,
) -> str | None:
    """Run one vision call for one photo; ``None`` on any failure."""
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": instructions},
                {"type": "image_url", "image_url": {"url": image.url}},
            ],
        }
    ]
    completion_kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "api_key": api_key,
        "timeout": timeout if timeout is not None else settings.llm_timeout_seconds,
        "num_retries": num_retries if num_retries is not None else settings.llm_max_retries,
        "max_tokens": _MAX_OBSERVATION_TOKENS,
        **reasoning_kwargs(model, settings.llm_vision_reasoning_effort),
    }
    # Kimi's kimi-k* models reject a custom temperature; omit it for them.
    if settings.llm_temperature is not None and _model_allows_custom_temperature(model):
        completion_kwargs["temperature"] = settings.llm_temperature
    if api_base:
        completion_kwargs["api_base"] = api_base

    tracker = AiCallTracker(
        telemetry,
        model=model,
        prompt_version=prompt_version,
        prompt_text=instructions if telemetry is not None else None,
    )
    try:
        started = time.perf_counter()
        async with tracker:
            response = await acompletion(**completion_kwargs)
            tracker.set_usage(_extract_usage(response))
            content = response_content(response)
    except Exception as exc:
        # Fail-open: a bad photo or a non-vision model must never break quote
        # generation — the draft is simply produced without photo evidence.
        logger.warning(
            "media_observation_failed",
            model=model,
            error_type=type(exc).__name__,
            error=str(exc)[:200],
        )
        return None

    observation = content.strip()
    logger.info(
        "media_observation_generated",
        model=model,
        duration_ms=round((time.perf_counter() - started) * 1000, 2),
        mime_type=image.mime_type,
        observation_chars=len(observation),
    )
    return observation or None


def redact_observations(
    observations: list[PhotoObservation],
    identifiers: list[str] | tuple[str, ...] = (),
) -> list[PhotoObservation]:
    """Remove direct identifiers from observation text before Kimi synthesis."""
    redacted: list[PhotoObservation] = []
    for obs in observations:
        redacted.append(
            PhotoObservation(
                summary=redact_customer_text(obs.summary, identifiers),
                equipment=redact_customer_text(obs.equipment, identifiers),
                condition=redact_customer_text(obs.condition, identifiers),
                safety_notes=redact_customer_text(obs.safety_notes, identifiers),
                confidence=obs.confidence,
            )
        )
    return redacted
