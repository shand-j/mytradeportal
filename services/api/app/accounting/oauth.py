"""Signed OAuth state tokens for the accounting provider callback.

The state parameter round-trips through the provider's authorization server.
We sign it as a short-lived JWT so the callback can verify the tenant and
provider without maintaining server-side state.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from jose import JWTError, jwt

from app.config import settings


@dataclass
class OAuthState:
    provider: str
    tenant_id: UUID
    nonce: str


_ALGORITHM = "HS256"
_TTL = timedelta(minutes=10)


def _secret() -> str:
    """Sign state with the auth secret; accounting tokens are encrypted separately."""
    secret: str = settings.auth_secret_key
    return secret


def create_oauth_state(provider: str, tenant_id: UUID, nonce: str) -> str:
    """Return a signed JWT to use as the OAuth state parameter."""
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "provider": provider,
        "tenant_id": str(tenant_id),
        "nonce": nonce,
        "iat": now,
        "exp": now + _TTL,
    }
    return jwt.encode(payload, _secret(), algorithm=_ALGORITHM)


def decode_oauth_state(state: str) -> OAuthState:
    """Decode and validate a state JWT.

    Raises ``ValueError`` if the token is invalid, expired, or malformed.
    """
    try:
        payload = jwt.decode(state, _secret(), algorithms=[_ALGORITHM])
    except JWTError as exc:
        raise ValueError("Invalid OAuth state") from exc
    return OAuthState(
        provider=str(payload["provider"]),
        tenant_id=UUID(str(payload["tenant_id"])),
        nonce=str(payload["nonce"]),
    )
