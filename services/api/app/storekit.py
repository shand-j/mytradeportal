"""StoreKit signed-payload verification and launch product mapping."""

from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from appstoreserverlibrary.models.Environment import Environment
from appstoreserverlibrary.models.JWSRenewalInfoDecodedPayload import JWSRenewalInfoDecodedPayload
from appstoreserverlibrary.models.JWSTransactionDecodedPayload import JWSTransactionDecodedPayload
from appstoreserverlibrary.models.ResponseBodyV2DecodedPayload import ResponseBodyV2DecodedPayload
from appstoreserverlibrary.signed_data_verifier import SignedDataVerifier, VerificationException

from app.config import settings

STOREKIT_PRODUCT_PLANS = {
    "com.mytradeportal.launch.sole_monthly": "sole_trader",
    "com.mytradeportal.launch.sole_annual": "sole_trader",
    "com.mytradeportal.launch.pro_monthly": "pro",
    "com.mytradeportal.launch.pro_annual": "pro",
    "com.mytradeportal.launch.team_monthly": "team",
    "com.mytradeportal.launch.team_annual": "team",
}


class StoreKitConfigurationError(ValueError):
    pass


class StoreKitValidationError(ValueError):
    pass


def _environment() -> Environment:
    try:
        return Environment(settings.apple_environment)
    except ValueError as exc:
        raise StoreKitConfigurationError("APPLE_ENVIRONMENT must be Sandbox or Production") from exc


@lru_cache(maxsize=1)
def _signed_data_verifier() -> SignedDataVerifier:
    environment = _environment()
    if environment is Environment.PRODUCTION and settings.apple_app_apple_id is None:
        raise StoreKitConfigurationError("APPLE_APPLE_ID is required in production")
    root_certificate = (Path(__file__).parent / "certificates" / "AppleRootCA-G3.cer").read_bytes()
    return SignedDataVerifier(
        root_certificates=[root_certificate],
        enable_online_checks=environment is Environment.PRODUCTION,
        environment=environment,
        bundle_id=settings.apple_bundle_id,
        app_apple_id=settings.apple_app_apple_id,
    )


def verify_storekit_transaction(signed_transaction: str) -> JWSTransactionDecodedPayload:
    try:
        return _signed_data_verifier().verify_and_decode_transaction(signed_transaction)
    except VerificationException as exc:
        raise StoreKitValidationError("Invalid App Store transaction") from exc


def verify_storekit_notification(signed_payload: str) -> ResponseBodyV2DecodedPayload:
    try:
        return _signed_data_verifier().verify_and_decode_notification(signed_payload)
    except VerificationException as exc:
        raise StoreKitValidationError("Invalid App Store notification") from exc


def verify_storekit_renewal_info(signed_renewal_info: str) -> JWSRenewalInfoDecodedPayload:
    try:
        return _signed_data_verifier().verify_and_decode_renewal_info(signed_renewal_info)
    except VerificationException as exc:
        raise StoreKitValidationError("Invalid App Store renewal information") from exc


def reset_storekit_verifier() -> None:
    _signed_data_verifier.cache_clear()


def _timestamp(value: int | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(value / 1000, tz=UTC).replace(tzinfo=None)


def apply_storekit_transaction(
    subscription: object, transaction: JWSTransactionDecodedPayload
) -> None:
    """Apply a verified transaction to a Subscription without storing its signed payload."""
    from app.models import Subscription

    if not isinstance(subscription, Subscription):
        raise TypeError("subscription must be a Subscription")
    if not transaction.productId or transaction.productId not in STOREKIT_PRODUCT_PLANS:
        raise StoreKitValidationError("Unknown StoreKit product")
    if not transaction.originalTransactionId or not transaction.transactionId:
        raise StoreKitValidationError("Incomplete StoreKit transaction")

    previous = (subscription.provider_payload or {}).get("storekit", {})
    if (
        previous.get("original_transaction_id") == transaction.originalTransactionId
        and transaction.purchaseDate is not None
        and previous.get("purchase_date") is not None
        and transaction.purchaseDate < previous["purchase_date"]
    ):
        return

    expires_at = _timestamp(transaction.expiresDate)
    revoked_at = _timestamp(transaction.revocationDate)
    now = datetime.utcnow()
    is_trial = transaction.rawOfferType == 1
    is_active = revoked_at is None and expires_at is not None and expires_at > now

    subscription.plan_key = STOREKIT_PRODUCT_PLANS[transaction.productId]
    subscription.status = "canceled" if not is_active else "trialing" if is_trial else "active"
    subscription.storekit_original_transaction_id = transaction.originalTransactionId
    subscription.storekit_transaction_id = transaction.transactionId
    subscription.storekit_product_id = transaction.productId
    subscription.storekit_environment = transaction.rawEnvironment
    if subscription.storekit_auto_renew_status is None:
        subscription.storekit_auto_renew_status = is_active
    subscription.current_period_start = _timestamp(transaction.purchaseDate)
    subscription.current_period_end = expires_at
    subscription.trial_ends_at = expires_at if is_active and is_trial else None
    subscription.canceled_at = revoked_at if revoked_at is not None else None
    subscription.provider_payload = {
        **(subscription.provider_payload or {}),
        "storekit": {
            "original_transaction_id": transaction.originalTransactionId,
            "transaction_id": transaction.transactionId,
            "product_id": transaction.productId,
            "environment": transaction.rawEnvironment,
            "offer_type": transaction.rawOfferType,
            "purchase_date": transaction.purchaseDate,
        },
    }
