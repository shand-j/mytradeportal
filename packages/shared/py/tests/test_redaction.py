"""Unit tests for PII/secret redaction in structured logs."""

from __future__ import annotations

import json
from typing import Any

import pytest
from mtp_shared.redaction import (
    REDACTED,
    REDACTED_CARD,
    REDACTED_EMAIL,
    REDACTED_PHONE,
    redact_event_dict,
    redact_sensitive,
    redact_sensitive_processor,
)


@pytest.mark.parametrize(
    ("key",),
    [
        ("password",),
        ("api_key",),
        ("api-key",),
        ("apiKey",),
        ("auth_token",),
        ("accessToken",),
        ("client_secret",),
        ("csrf_token",),
        ("session_cookie",),
        ("credit_card",),
        ("private_key",),
    ],
)
def test_sensitive_keys_are_redacted_entirely(key: str) -> None:
    value = {key: "super-secret-value"}
    result = redact_sensitive(value)
    assert result == {key: REDACTED}


def test_non_sensitive_keys_are_preserved() -> None:
    value = {"user_id": "123", "event": "login", "count": 42}
    assert redact_sensitive(value) == value


def test_emails_are_redacted_in_strings() -> None:
    value = "Contact owner@example.com for help."
    assert redact_sensitive(value) == f"Contact {REDACTED_EMAIL} for help."


def test_uk_phone_numbers_are_redacted() -> None:
    assert redact_sensitive("Call 07123 456 789") == f"Call {REDACTED_PHONE}"
    assert redact_sensitive("Call +44 7123 456 789") == f"Call {REDACTED_PHONE}"
    assert redact_sensitive("Call 020 7946 0123") == f"Call {REDACTED_PHONE}"


def test_credit_card_numbers_are_redacted() -> None:
    assert redact_sensitive("Card 4111 1111 1111 1111 charged") == f"Card {REDACTED_CARD} charged"


def test_nested_structures_are_redacted_recursively() -> None:
    value: dict[str, Any] = {
        "user": {
            "email": "alice@example.com",
            "password": "hunter2",
            "phone": "07123 456 789",
        },
        "tokens": ["sk-abc123", "refresh-token"],
        "meta": {"count": 1},
    }
    result = redact_sensitive(value)
    assert result["user"]["email"] == REDACTED_EMAIL
    assert result["user"]["password"] == REDACTED
    assert result["user"]["phone"] == REDACTED_PHONE
    assert result["tokens"] == REDACTED
    assert result["meta"] == {"count": 1}


def test_event_dict_redaction() -> None:
    event = {
        "event": "user login for admin@example.com",
        "password": "secret",
        "request_id": "req-123",
    }
    redacted = redact_event_dict(event.copy())
    assert REDACTED_EMAIL in redacted["event"]
    assert "admin@example.com" not in redacted["event"]
    assert redacted["password"] == REDACTED
    assert redacted["request_id"] == "req-123"


def test_structlog_processor_redacts_output() -> None:
    """The redaction processor scrubs PII before JSON rendering."""
    event = {
        "event": "login_attempt",
        "email": "owner@example.com",
        "password": "plain-text-password",
        "token": "bearer-abc",
    }
    redacted_event = redact_sensitive_processor(None, "info", event)
    json_output = json.dumps(redacted_event)
    log_line = json.loads(json_output)
    assert REDACTED_EMAIL in log_line["email"]
    assert log_line["password"] == REDACTED
    assert log_line["token"] == REDACTED
    assert "owner@example.com" not in json_output
    assert "plain-text-password" not in json_output
    assert "bearer-abc" not in json_output


def test_redact_sensitive_processor_signature() -> None:
    event = {"event": "test", "api_key": "secret"}
    result = redact_sensitive_processor(None, "info", event)
    assert result["api_key"] == REDACTED
