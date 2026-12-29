"""Encrypted storage for OAuth tokens at rest.

Uses Fernet (symmetric AES-128 in CBC mode via the ``cryptography`` library)
with a key derived from ``ACCOUNTING_TOKEN_ENCRYPTION_KEY``. In local
development only, the key may fall back to a hash of ``AUTH_SECRET_KEY`` so
tests and first-run boot work without extra configuration. Production refuses
to start without an explicit encryption key.
"""

from __future__ import annotations

import base64
import hashlib
import os

import structlog
from cryptography.fernet import Fernet

from app.config import settings

logger = structlog.get_logger("app.accounting.crypto")

_ENV_KEY = "ACCOUNTING_TOKEN_ENCRYPTION_KEY"


def _derive_key(material: str) -> bytes:
    """Return a URL-safe base64-encoded 32-byte Fernet key from arbitrary text."""
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _encryption_key() -> bytes:
    """Resolve the Fernet key from env, with a dev-only fallback."""
    explicit = os.environ.get(_ENV_KEY, "").strip()
    if explicit:
        return _derive_key(explicit)
    if settings.environment == "production":
        raise RuntimeError(f"{_ENV_KEY} must be set in production to encrypt accounting tokens")
    logger.warning(
        "accounting_token_encryption_key_fallback",
        reason=f"{_ENV_KEY} not set; deriving key from AUTH_SECRET_KEY (dev only)",
    )
    return _derive_key(settings.auth_secret_key)


_FERNET = None


def _fernet() -> Fernet:
    """Lazy singleton Fernet instance."""
    global _FERNET
    if _FERNET is None:
        _FERNET = Fernet(_encryption_key())
    return _FERNET


def encrypt_token(value: str) -> str:
    """Encrypt a token and return the base64 ciphertext."""
    return _fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_token(value: str) -> str:
    """Decrypt a ciphertext token."""
    return _fernet().decrypt(value.encode("utf-8")).decode("utf-8")


def safe_token_payload(payload: dict[str, object] | None) -> dict[str, object]:
    """Keep provider metadata without duplicating bearer credentials into JSONB."""
    return {
        key: value
        for key, value in (payload or {}).items()
        if key.lower() not in {"access_token", "refresh_token", "id_token"}
    }
