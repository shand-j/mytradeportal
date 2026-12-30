"""OVHcloud AI Endpoints helpers for real-time photo captioning.

OVHcloud AI Endpoints exposes OpenAI-compatible chat/completions endpoints.
The integration is opt-in per environment: when ``OVHCLOUD_AI_ENDPOINT_URL``,
``OVHCLOUD_AI_ENDPOINT_TOKEN`` and ``OVHCLOUD_VISION_MODEL`` are all set,
photo captioning routes through the OVHcloud endpoint instead of the generic
``LLM_VISION_*`` configuration.

Photos are always processed one per API call.  Batch inference is explicitly
disabled so customer photos are analysed in real time and never retained by
the provider beyond the request itself.
"""

from __future__ import annotations

from urllib.parse import urlparse

from app.config import settings

OVHCLOUD_HOST_SUFFIX = "endpoints.ai.cloud.ovh.net"


def is_ovhcloud_endpoint(api_base: str) -> bool:
    """Return ``True`` when ``api_base`` points at an OVHcloud AI Endpoints host."""
    host = (urlparse(api_base).hostname or "").lower()
    return host == OVHCLOUD_HOST_SUFFIX or host.endswith(f".{OVHCLOUD_HOST_SUFFIX}")


def is_ovhcloud_configured() -> bool:
    """OVHcloud photo-AI is active only when all three required values are set."""
    return bool(
        settings.ovhcloud_ai_endpoint_url
        and settings.ovhcloud_ai_endpoint_token
        and settings.ovhcloud_vision_model
    )


def resolve_ovhcloud_vision_route() -> tuple[str, str, str, int, int] | None:
    """Return (model, api_key, api_base, timeout_seconds, max_retries) for OVHcloud.

    Returns ``None`` when the OVHcloud route is not fully configured.
    """
    if not is_ovhcloud_configured():
        return None
    return (
        settings.ovhcloud_vision_model,
        settings.ovhcloud_ai_endpoint_token,
        settings.ovhcloud_ai_endpoint_url,
        settings.ovhcloud_vision_timeout_seconds,
        settings.ovhcloud_vision_max_retries,
    )


class PhotoBatchNotAllowedError(RuntimeError):
    """Raised if any code path attempts batch inference for customer photos."""

    def __init__(self, message: str = "Batch photo inference is not allowed") -> None:
        super().__init__(message)
