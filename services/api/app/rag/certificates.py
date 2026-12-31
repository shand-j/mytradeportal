"""Conservative AI drafting for BS 7671:2018+A4:2026 condition reports."""

import json
import re
from typing import Any

import structlog
from litellm import acompletion

from app.ai_telemetry import AiCallContext, AiCallTracker
from app.config import settings
from app.llm_privacy import redact_customer_text
from app.rag.response import reasoning_kwargs, response_content
from app.schemas import CertificatePayload

logger = structlog.getLogger(__name__)

_PROMPT = """Draft an Electrical Installation Condition Report (EICR) using BS 7671:2018+A4:2026.
Return one JSON object matching the supplied schema. Use only facts explicitly present in the
transcript or photo observations. Never invent test measurements, protective-device ratings,
dates, qualifications or compliance. Leave unknown strings empty and dates null. Start
overall_assessment as needs_review unless C1/C2 observations require unsatisfactory. Use only
C1, C2, C3 or FI observation codes. Include a circuit entry only when circuit details were stated.
Every C1/C2 observation needs factual description and any explicitly stated remedial action.

Schema keys: client_name, client_address, installation_address, inspection_date (YYYY-MM-DD or null),
inspector_name, qualification_reference, extent, limitations, overall_assessment,
next_inspection_date (YYYY-MM-DD or null), supply_details, observations, circuits, notes.
Observation keys: code, description, circuit_reference, location, remedial_action.
Circuit keys: circuit_reference, description, protective_device, rating_amps, zs_ohms,
insulation_resistance_megohms, polarity_verified (true/false/null), rcd_trip_ms, notes.
"""


def _deterministic_draft(transcript: str) -> dict[str, Any]:
    observations = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", transcript):
        match = re.search(r"\b(C1|C2)\b", sentence, re.IGNORECASE)
        if not match:
            continue
        circuit = re.search(r"\bcircuit\s+(\d+)\b", sentence, re.IGNORECASE)
        observations.append(
            {
                "code": match.group(1).upper(),
                "description": sentence.strip(),
                "circuit_reference": f"Circuit {circuit.group(1)}" if circuit else "",
                "location": "",
                "remedial_action": "",
            }
        )
    return CertificatePayload.model_validate(
        {
            "observations": observations,
            "overall_assessment": "unsatisfactory" if observations else "needs_review",
            "notes": "Deterministic provider draft; all unconfirmed fields require review.",
        }
    ).model_dump(mode="json")


async def generate_certificate_draft(
    transcript: str,
    photo_observations: list[str],
    *,
    telemetry: AiCallContext | None = None,
    privacy_identifiers: list[str] | tuple[str, ...] = (),
) -> tuple[CertificatePayload, dict[str, Any]]:
    """Generate a review-only report without filling missing technical evidence."""
    if settings.llm_provider_mode.strip().lower() in {"double", "staging_double", "deterministic"}:
        return (
            CertificatePayload.model_validate(_deterministic_draft(transcript)),
            {
                "provider": "deterministic",
                "model": "certificate-double",
                "review_required": True,
            },
        )

    content = f"Transcript:\n{transcript}\n\nPhoto observations:\n" + (
        "\n".join(f"- {item}" for item in photo_observations) or "None available"
    )
    # Knowledge retrieval seam: licensed safety/regulation guidance (GS38,
    # asbestos switchgear/fuse-box sheets, Approved Document P) informs
    # observation/remedial wording only — never measurements or compliance.
    knowledge_chunks: list[dict[str, Any]] = []
    try:
        from app.rag.retrieval import search_knowledge_chunks

        knowledge_chunks = await search_knowledge_chunks(
            transcript[:2000], top_k=3, doc_types=["safety", "regulation"]
        )
    except Exception:  # retrieval is supplementary; drafting must not break
        knowledge_chunks = []
    if knowledge_chunks:
        from app.rag.generation import _citation_label

        guidance = "\n".join(
            f"[{_citation_label(c)}]\n{str(c.get('text') or '').strip()}"
            for c in knowledge_chunks
            if str(c.get("text") or "").strip()
        )
        if guidance:
            content += (
                "\n\nLicensed guidance for observation/remedial wording only "
                "(do not invent facts from it):\n" + guidance
            )
    content = redact_customer_text(content, privacy_identifiers)
    tracker = AiCallTracker(
        telemetry,
        model=settings.llm_model,
        prompt_version="certificate-eICR.v1",
        prompt_text=_PROMPT,
    )
    try:
        async with tracker:
            response = await acompletion(
                model=settings.llm_model,
                messages=[
                    {"role": "system", "content": _PROMPT},
                    {"role": "user", "content": content},
                ],
                api_key=settings.resolved_llm_api_key,
                api_base=settings.llm_api_base or None,
                timeout=settings.llm_timeout_seconds,
                num_retries=settings.llm_max_retries,
                response_format={"type": "json_object"},
                max_tokens=6000,
                **reasoning_kwargs(settings.llm_model, settings.llm_extraction_reasoning_effort),
            )
    except Exception as exc:
        logger.warning("certificate_generation_failed", error_type=type(exc).__name__)
        raise RuntimeError("Certificate AI is unavailable") from exc

    raw = response_content(response)
    try:
        parsed = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
        payload = CertificatePayload.model_validate(parsed)
    except (json.JSONDecodeError, ValueError) as exc:
        # Locations/types only, never values (transcript may carry PII).
        errors = getattr(exc, "errors", None)
        detail = (
            [(tuple(e.get("loc", ())), e.get("type")) for e in errors()]
            if callable(errors)
            else type(exc).__name__
        )
        logger.warning("certificate_draft_invalid", error_detail=str(detail)[:500])
        raise RuntimeError("Certificate AI returned an invalid draft") from exc
    from app.rag.generation import knowledge_citations

    return payload, {
        "provider": "llm",
        "model": settings.llm_model,
        "review_required": True,
        "knowledge_citations": knowledge_citations(knowledge_chunks),
    }
