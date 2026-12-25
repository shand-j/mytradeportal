"""Apple App Store Server Notifications V2 JWS verification."""

import base64
from datetime import UTC, datetime
from itertools import pairwise
from typing import Any

import jwt
from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.config import (
    APP_STORE_BUNDLE_ID,
    APP_STORE_ENVIRONMENT,
    APP_STORE_NOTIFICATION_PUBLIC_KEY,
    APP_STORE_ROOT_CA_PEM,
)


class AppStoreVerificationError(ValueError):
    pass


class AppStoreConfigurationError(RuntimeError):
    pass


def _configured_public_key() -> ec.EllipticCurvePublicKey | None:
    if not APP_STORE_NOTIFICATION_PUBLIC_KEY:
        return None
    try:
        key = serialization.load_pem_public_key(APP_STORE_NOTIFICATION_PUBLIC_KEY.encode())
    except ValueError as exc:
        raise AppStoreConfigurationError("Invalid App Store test public key") from exc
    if not isinstance(key, ec.EllipticCurvePublicKey):
        raise AppStoreConfigurationError("App Store notification key must be an EC public key")
    return key


def _x5c_public_key(token: str) -> ec.EllipticCurvePublicKey:
    if not APP_STORE_ROOT_CA_PEM:
        raise AppStoreConfigurationError("Apple root certificate is not configured")
    try:
        headers = jwt.get_unverified_header(token)
        encoded_chain = headers["x5c"]
        chain = [x509.load_der_x509_certificate(base64.b64decode(cert)) for cert in encoded_chain]
        root = x509.load_pem_x509_certificate(APP_STORE_ROOT_CA_PEM.encode())
    except (KeyError, TypeError, ValueError, jwt.PyJWTError) as exc:
        raise AppStoreVerificationError("Invalid App Store certificate chain") from exc
    if not chain:
        raise AppStoreVerificationError("Missing App Store certificate chain")
    if chain[-1].fingerprint(hashes.SHA256()) != root.fingerprint(hashes.SHA256()):
        chain.append(root)
    if len(chain) < 2:
        raise AppStoreVerificationError("Incomplete App Store certificate chain")

    now = datetime.now(UTC)
    try:
        for certificate, issuer in pairwise(chain):
            if certificate.not_valid_before_utc > now or certificate.not_valid_after_utc <= now:
                raise AppStoreVerificationError("Expired App Store certificate chain")
            certificate.verify_directly_issued_by(issuer)
    except (TypeError, ValueError, InvalidSignature, UnsupportedAlgorithm) as exc:
        if isinstance(exc, AppStoreVerificationError):
            raise
        raise AppStoreVerificationError("Untrusted App Store certificate chain") from exc

    key = chain[0].public_key()
    if not isinstance(key, ec.EllipticCurvePublicKey):
        raise AppStoreVerificationError("App Store leaf certificate is not an EC key")
    return key


def _verification_key(token: str) -> ec.EllipticCurvePublicKey:
    configured = _configured_public_key()
    return configured if configured is not None else _x5c_public_key(token)


def _decode_jws(token: str, key: ec.EllipticCurvePublicKey) -> dict[str, Any]:
    try:
        if jwt.get_unverified_header(token).get("alg") != "ES256":
            raise AppStoreVerificationError("Unexpected App Store JWS algorithm")
        payload = jwt.decode(
            token,
            key,
            algorithms=["ES256"],
            options={"verify_exp": False, "verify_iat": False},
        )
    except jwt.PyJWTError as exc:
        raise AppStoreVerificationError("Invalid App Store JWS signature") from exc
    if not isinstance(payload, dict):
        raise AppStoreVerificationError("Invalid App Store JWS payload")
    return payload


def decode_app_store_notification(
    signed_payload: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    key = _verification_key(signed_payload)
    notification = _decode_jws(signed_payload, key)
    data = notification.get("data") or {}
    if not isinstance(data, dict):
        raise AppStoreVerificationError("Invalid App Store notification data")
    if APP_STORE_BUNDLE_ID and data and data.get("bundleId") != APP_STORE_BUNDLE_ID:
        raise AppStoreVerificationError("Unexpected App Store bundle ID")
    if APP_STORE_ENVIRONMENT and data and data.get("environment") != APP_STORE_ENVIRONMENT:
        raise AppStoreVerificationError("Unexpected App Store environment")

    transaction: dict[str, Any] = {}
    renewal: dict[str, Any] = {}
    if data.get("signedTransactionInfo"):
        signed_transaction = str(data["signedTransactionInfo"])
        transaction = _decode_jws(signed_transaction, _verification_key(signed_transaction))
    if data.get("signedRenewalInfo"):
        signed_renewal = str(data["signedRenewalInfo"])
        renewal = _decode_jws(signed_renewal, _verification_key(signed_renewal))
    return notification, transaction, renewal
