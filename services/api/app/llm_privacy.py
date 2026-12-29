"""Data-minimisation and processing-region controls for outbound AI calls."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", re.IGNORECASE)
_PHONE = re.compile(r"(?<!\d)(?:\+44\s?\d[\d\s()-]{8,14}|0\d[\d\s()-]{8,14})(?!\d)")
_ADDRESS = re.compile(
    r"\b\d+[A-Z]?\s+[A-Z0-9][A-Z0-9 .'-]*\s+"
    r"(?:Street|St|Road|Rd|Avenue|Ave|Lane|Drive|Close|Court|Way|Place|Crescent|Grove|Terrace)\b"
    r"(?:\s+[A-Z0-9][A-Z0-9 .'-]*)?",
    re.IGNORECASE,
)
_SENSITIVE_KEYS = ("name", "email", "phone", "address", "postcode")


def is_moonshot_first_party(api_base: str) -> bool:
    """Recognise the first-party host without misclassifying UK/EU open-weight hosts."""
    host = (urlparse(api_base).hostname or "").lower()
    return host in {"api.moonshot.ai", "api.moonshot.cn"} or host.endswith(".moonshot.ai")


def vision_processing_allowed(api_base: str, processing_region: str) -> bool:
    """Photos require an explicit UK/EEA-hosted route, never Moonshot first-party."""
    return (
        processing_region.strip().lower() == "uk_eu"
        and bool(api_base.strip())
        and not is_moonshot_first_party(api_base)
    )


def sensitive_values(value: Any) -> list[str]:
    """Collect direct identifiers from known contact/address mapping keys."""
    output: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if any(part in str(key).lower() for part in _SENSITIVE_KEYS):
                output.extend(
                    str(item).strip() for item in (item if isinstance(item, list) else [item])
                )
            output.extend(sensitive_values(item))
    elif isinstance(value, list):
        for item in value:
            output.extend(sensitive_values(item))
    return list(dict.fromkeys(item for item in output if item and item != "None"))


def direct_identifiers(*records: Any) -> list[str]:
    """Collect identifiers from mappings and contact/tenant-like objects."""
    output: list[str] = []
    for record in records:
        if record is None:
            continue
        if isinstance(record, dict):
            output.extend(sensitive_values(record))
            continue
        for attribute in ("name", "full_name", "email", "phone", "address", "postcode"):
            value = getattr(record, attribute, None)
            if isinstance(value, str) and value.strip():
                output.append(value.strip())
    return list(dict.fromkeys(output))


def redact_customer_text(text: str, identifiers: list[str] | tuple[str, ...] = ()) -> str:
    """Remove direct contact identifiers before prompts or telemetry leave the API."""
    redacted = str(text)
    values = sorted(set(identifiers), key=len, reverse=True)
    for value in values:
        candidate = value.strip()
        if len(candidate) >= 2:
            redacted = re.sub(re.escape(candidate), "[redacted]", redacted, flags=re.IGNORECASE)
    redacted = _EMAIL.sub("[redacted-email]", redacted)
    redacted = _POSTCODE.sub("[redacted-postcode]", redacted)
    redacted = _PHONE.sub("[redacted-phone]", redacted)
    return _ADDRESS.sub("[redacted-address]", redacted)
