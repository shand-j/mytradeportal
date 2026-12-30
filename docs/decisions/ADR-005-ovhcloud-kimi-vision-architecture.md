# ADR-005 — OVHcloud vision observations + Kimi text synthesis

## Status

Draft / implementation branch for issue #551. Depends on the OVHcloud AI Endpoints route introduced in #546/#596.

## Context

Customer photos attached to quote requests and job records contain valuable site evidence (consumer-unit type, visible damage, test-meter readings). Sending those photos to a first-party LLM provider would breach the privacy design established in #461/#528. OVHcloud AI Endpoints (EU datacentres; not France-guaranteed and no region choice) is the approved UK/EEA-hosted open-weight route for photo inference.

Two risks must be balanced:

1. **Privacy and data-locality** — customer photos must stay within UK/EEA and never reach Moonshot's first-party vision API.
2. **Quote quality** — the flagship text model (`openai/kimi-k3.1-pro`) is currently stronger at UK domestic electrical reasoning and quoting than an open-weight vision model, and its training terms are already approved.

## Decision

**Combine, do not replace.**

- OVHcloud Qwen vision produces short, structured, redacted photo observations.
- The flagship text model (Kimi) synthesises the final quote from the redacted job notes plus the vision observations.
- Photos are sent to OVHcloud one image per request (batch inference is prohibited); only observation text ever reaches Kimi.

### Quote flow

1. Customer attaches photo(s) to a quote request.
2. `app.rag.vision.caption_images` routes each image through the configured vision endpoint (OVHcloud when `OVHCLOUD_AI_ENDPOINT_URL`, `OVHCLOUD_AI_ENDPOINT_TOKEN` and `OVHCLOUD_VISION_MODEL` are set; otherwise the generic `LLM_VISION_*` route, still subject to the `uk_eu` region guard).
3. Each call returns a `PhotoObservation` structure (`summary`, `equipment`, `condition`, `safety_notes`, `confidence`).
4. Observations are redacted for direct identifiers before being stored or passed to the quote generator.
5. The quote generator renders the observations as confirmed site facts in the Kimi prompt.
6. The mechanical confidence rubric receives a small `photo_evidence` bonus when usable observations are present.

### Job-page vision draft aid

Job photos can also be analysed on demand for three staff-aid purposes:

- **Diagnostics** — `POST /jobs/{job_id}/vision/diagnostics` returns structured observations and suggested fault patterns; output is labelled `draft_aid` and never a diagnosis.
- **Certification support** — existing `/certificates/draft` already sources job photos for BS 7671 EICR drafting; the competent electrician must review and sign.
- **Testing support** — `POST /jobs/{job_id}/vision/testing` returns a draft transcription of test-result photos; the electrician must confirm every value before recording it.

All three endpoints fail open: if OVHcloud is unavailable or unconfigured they return an `unavailable_reason` and the staff UI shows the unavailable state.

## Consequences

- Quote quality is preserved because Kimi still performs the final synthesis.
- Privacy is preserved because raw customer photos never leave the UK/EEA OVHcloud route and identifiers are redacted from observations before they reach Kimi.
- The architecture is fail-open: missing credentials, provider errors or batch attempts never block the core quote or job flow.
- Production activation remains gated by an Art. 28/Appendix 10 DPA with OVHcloud and explicit Railway credential configuration.
