"""PII / secret redaction for structured logs and telemetry.

Redacts credentials, tokens, emails, phone numbers and payment card numbers
from log event dictionaries and plain strings. Designed to be inserted as a
structlog processor and reused across the API, admin and data-pipeline
services.
"""

import re
from collections.abc import MutableMapping
from typing import Any

# Keys whose values should be redacted entirely, regardless of content.
# Includes common credential/token names and their snake/camel/kebab variants.
_SENSITIVE_KEY_RE = re.compile(
    r"^(.+[_\-.])?(password|passwd|pwd|secret|api[_\-]?key|apikey|auth[_\-]?token|"
    r"access[_\-]?token|refresh[_\-]?token|id[_\-]?token|token|bearer|authorization|"
    r"private[_\-]?key|public[_\-]?key|client[_\-]?secret|csrf|session|cookie|"
    r"credential|credit[_\-]?card|card[_\-]?number|cvv|cvc|pin)s?([_\-.].+)?$",
    re.IGNORECASE,
)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# UK mobile and landline patterns, including E.164. Deliberately conservative
# to avoid matching every 11-digit number.
_PHONE_RE = re.compile(
    r"(?:\+44\s?|0)(?:1\d{3}|7\d{3}|[1-9]\d{1,3})\s?\d{3,4}\s?\d{3,4}",
)

# 13-19 digit card numbers, optionally grouped by spaces or hyphens.
_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")

REDACTED = "[REDACTED]"
REDACTED_EMAIL = "[REDACTED_EMAIL]"
REDACTED_PHONE = "[REDACTED_PHONE]"
REDACTED_CARD = "[REDACTED_CARD]"


def _redact_string(value: str) -> str:
    """Redact inline PII from a single string value."""
    value = _EMAIL_RE.sub(REDACTED_EMAIL, value)
    value = _PHONE_RE.sub(REDACTED_PHONE, value)
    value = _CARD_RE.sub(REDACTED_CARD, value)
    return value


def _is_sensitive_key(key: str) -> bool:
    """Return True if the key names a credential, token or secret field."""
    return bool(_SENSITIVE_KEY_RE.match(key))


def redact_sensitive(value: Any) -> Any:
    """Recursively redact secrets and PII from a value.

    Walks dicts, lists and strings. Dict keys are preserved so logs remain
    readable; values for sensitive keys are replaced with ``[REDACTED]`` and
    string values are scanned for emails, phone numbers and card numbers.
    """
    if isinstance(value, dict):
        return {
            key: REDACTED if _is_sensitive_key(key) else redact_sensitive(val)
            for key, val in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive(item) for item in value]
    if isinstance(value, str):
        return _redact_string(value)
    return value


def redact_event_dict(event_dict: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """Redact sensitive fields from a structlog event dictionary in place."""
    for key, value in event_dict.items():
        if _is_sensitive_key(key):
            event_dict[key] = REDACTED
        else:
            event_dict[key] = redact_sensitive(value)
    return event_dict


def redact_sensitive_processor(
    logger: Any, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """structlog processor that redacts secrets and PII before rendering."""
    return redact_event_dict(event_dict)
