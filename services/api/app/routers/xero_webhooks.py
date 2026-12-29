"""Signed, durable and replay-safe Xero webhook ingestion."""

from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import config
from app.accounting.xero_sync import XeroSync
from app.database import engine, get_db
from app.models import AccountingProvider, AccountingWebhookEvent
from app.rls import bypass_rls_for_transaction, set_tenant_in_session

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])
logger = structlog.get_logger("api.xero_webhooks")
_SUPPORTED_RESOURCES = {"contact", "invoice", "payment"}
DbDep = Annotated[AsyncSession, Depends(get_db)]


def verify_xero_signature(raw_body: bytes, signature: str) -> bool:
    """Xero signs the exact raw request body with base64 HMAC-SHA256."""
    if not config.XERO_WEBHOOK_KEY or not signature:
        return False
    expected = base64.b64encode(
        hmac.new(config.XERO_WEBHOOK_KEY.encode(), raw_body, hashlib.sha256).digest()
    ).decode()
    return hmac.compare_digest(expected, signature)


async def process_xero_events(receipts: list[tuple[str, str]]) -> None:
    """Process acknowledged events in independent tenant-scoped transactions."""
    for tenant_raw, event_raw in receipts:
        tenant_id = UUID(tenant_raw)
        event_id = UUID(event_raw)
        async with AsyncSession(engine) as session:
            try:
                await set_tenant_in_session(session, tenant_id)
                event = await session.get(AccountingWebhookEvent, event_id)
                provider = await session.scalar(
                    select(AccountingProvider).where(
                        AccountingProvider.tenant_id == tenant_id,
                        AccountingProvider.provider == "xero",
                    )
                )
                if event is None or provider is None or event.status == "processed":
                    continue
                await XeroSync(session, tenant_id, provider).sync_remote(
                    event.resource_type, event.resource_id
                )
                event.status = "processed"
                event.processed_at = datetime.utcnow()
                event.error = None
                await session.commit()
            except Exception as exc:
                await session.rollback()
                async with AsyncSession(engine) as failure_session:
                    await set_tenant_in_session(failure_session, tenant_id)
                    failed = await failure_session.get(AccountingWebhookEvent, event_id)
                    if failed is not None:
                        failed.status = "error"
                        failed.error = str(exc)[:1000]
                        await failure_session.commit()
                logger.warning(
                    "xero_webhook_processing_failed",
                    tenant_id=tenant_raw,
                    event_id=event_raw,
                    error=str(exc)[:300],
                )


@router.post("/xero")
async def receive_xero_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    session: DbDep,
) -> dict[str, Any]:
    """Authenticate and persist events before fast acknowledgement."""
    if not config.XERO_WEBHOOK_KEY:
        raise HTTPException(status_code=503, detail="xero_webhook_not_configured")
    raw = await request.body()
    if not verify_xero_signature(raw, request.headers.get("x-xero-signature", "")):
        raise HTTPException(status_code=401, detail="invalid_xero_signature")
    try:
        payload = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_json") from exc
    events = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(events, list):
        raise HTTPException(status_code=400, detail="invalid_xero_payload")
    if not events:
        return {"status": "ok", "received": 0}

    receipts: list[tuple[str, str]] = []
    ignored = 0
    duplicates = 0
    await bypass_rls_for_transaction(session)
    for event in events:
        if not isinstance(event, dict):
            ignored += 1
            continue
        external_id = str(event.get("eventId") or "")
        resource_type = str(event.get("resourceCategory") or "").lower()
        resource_id = str(event.get("resourceId") or "")
        organisation_id = str(event.get("tenantId") or "")
        if not all((external_id, resource_type, resource_id, organisation_id)):
            ignored += 1
            continue
        provider = await session.scalar(
            select(AccountingProvider).where(
                AccountingProvider.provider == "xero",
                AccountingProvider.provider_account_id == organisation_id,
            )
        )
        if provider is None:
            ignored += 1
            continue
        row = AccountingWebhookEvent(
            tenant_id=provider.tenant_id,
            provider="xero",
            provider_event_id=external_id,
            resource_type=resource_type,
            resource_id=resource_id,
            event_type=str(event.get("eventType") or ""),
            payload=event,
        )
        if resource_type not in _SUPPORTED_RESOURCES:
            row.status = "ignored"
            row.processed_at = datetime.utcnow()
        try:
            async with session.begin_nested():
                session.add(row)
                await session.flush()
        except IntegrityError:
            duplicates += 1
            continue
        if row.status == "pending":
            receipts.append((str(provider.tenant_id), str(row.id)))
    await session.commit()
    if receipts:
        background_tasks.add_task(process_xero_events, receipts)
    return {
        "status": "ok",
        "received": len(receipts),
        "ignored": ignored,
        "duplicates": duplicates,
    }
