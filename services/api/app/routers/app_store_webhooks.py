"""App Store Server Notifications V2 webhook."""

from typing import Any
from uuid import UUID

import structlog
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.app_store import (
    AppStoreConfigurationError,
    AppStoreVerificationError,
    decode_app_store_notification,
)
from app.database import engine
from app.entitlements import (
    app_store_entitlement_status,
    app_store_plan_key,
    parse_auto_renew_status,
    parse_event_datetime,
    upsert_entitlement,
)
from app.models import Tenant
from app.subscription_notifications import maybe_send_subscription_confirmation

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])
logger = structlog.get_logger("api.app_store_webhooks")

SUPPORTED_NOTIFICATIONS = frozenset(
    {
        "SUBSCRIBED",
        "DID_RENEW",
        "EXPIRED",
        "DID_FAIL_TO_RENEW",
        "GRACE_PERIOD_EXPIRED",
        "REFUND",
        "REVOKE",
        "DID_CHANGE_RENEWAL_STATUS",
    }
)


class AppStoreNotificationRequest(BaseModel):
    signed_payload: str = Field(alias="signedPayload", min_length=1)


def _tenant_id(transaction: dict[str, Any], data: dict[str, Any]) -> UUID | None:
    value = transaction.get("appAccountToken") or data.get("appAccountToken")
    try:
        return UUID(str(value)) if value else None
    except (ValueError, TypeError, AttributeError):
        return None


@router.post("/app-store")
async def app_store_webhook(data: AppStoreNotificationRequest) -> dict[str, str]:
    try:
        notification, transaction, renewal = decode_app_store_notification(data.signed_payload)
    except AppStoreConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="App Store notification verification is not configured",
        ) from exc
    except AppStoreVerificationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid App Store notification signature",
        ) from exc

    notification_type = str(notification.get("notificationType") or "")
    if notification_type not in SUPPORTED_NOTIFICATIONS:
        return {"status": "ignored"}
    event_id = str(notification.get("notificationUUID") or "")
    event_data = notification.get("data") or {}
    subscription_id = str(transaction.get("originalTransactionId") or "")
    product_id = str(transaction.get("productId") or "")
    tenant_id = _tenant_id(transaction, event_data)
    if not event_id or not subscription_id or not product_id or not transaction or not renewal:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incomplete App Store subscription notification",
        )

    occurred_at = parse_event_datetime(notification.get("signedDate"))
    raw_event = {"notification": notification, "transaction": transaction, "renewal": renewal}
    if tenant_id is None:
        logger.warning(
            "app_store_entitlement_unmatched",
            event_id=event_id,
            reason="missing_or_invalid_app_account_token",
        )
        return {"status": "unmatched"}

    async with AsyncSession(engine) as session:
        tenant = await session.get(Tenant, tenant_id)
        if tenant is None:
            logger.warning(
                "app_store_entitlement_unmatched", event_id=event_id, reason="tenant_not_found"
            )
            return {"status": "unmatched"}
        auto_renew_status = renewal.get("autoRenewStatus")
        auto_renew_enabled = parse_auto_renew_status(auto_renew_status)
        entitlement_status = app_store_entitlement_status(
            notification_type,
            notification.get("subtype"),
            auto_renew_status,
        )
        canceled_at = occurred_at if entitlement_status in {"canceled", "refunded"} else None
        entitlement, result = await upsert_entitlement(
            session,
            tenant_id=tenant_id,
            channel="app_store",
            product_id=product_id,
            plan_key=app_store_plan_key(product_id),
            subscription_id=subscription_id,
            status=entitlement_status,
            expires_at=parse_event_datetime(
                renewal.get("gracePeriodExpiresDate") or transaction.get("expiresDate")
            ),
            started_at=parse_event_datetime(
                transaction.get("purchaseDate") or transaction.get("originalPurchaseDate")
            ),
            canceled_at=canceled_at,
            event_id=event_id,
            event_occurred_at=occurred_at,
            raw_event=raw_event,
            auto_renew_enabled=auto_renew_enabled,
        )
        if entitlement.status == "active":
            await maybe_send_subscription_confirmation(
                session,
                tenant_id=tenant_id,
                provider_subscription_id=entitlement.id,
                plan_key=entitlement.plan_key,
                channel="app_store",
            )
        await session.commit()
    return {"status": result}
