"""Scheduled Xero reconciliation for missed webhooks and local changes."""

from __future__ import annotations

import asyncio
from datetime import datetime

import structlog
from sqlalchemy import select

from app import config
from app.accounting.xero_sync import XeroSync
from app.database import AsyncSessionLocal
from app.models import AccountingProvider, AccountingWebhookEvent
from app.rls import bypass_rls_for_transaction, set_tenant_in_session

logger = structlog.get_logger("app.accounting.tasks")


async def run_accounting_sync_tick() -> dict[str, int]:
    """Reconcile each connected Xero organisation in an isolated transaction."""
    summary = {"synced": 0, "errors": 0}
    async with AsyncSessionLocal() as discovery:
        await bypass_rls_for_transaction(discovery)
        rows = (
            await discovery.execute(
                select(AccountingProvider.id, AccountingProvider.tenant_id).where(
                    AccountingProvider.provider == "xero",
                    AccountingProvider.status == "connected",
                )
            )
        ).all()
    provider_ids = [(row[0], row[1]) for row in rows]
    for provider_id, tenant_id in provider_ids:
        async with AsyncSessionLocal() as session:
            try:
                await set_tenant_in_session(session, tenant_id)
                provider = await session.scalar(
                    select(AccountingProvider)
                    .where(AccountingProvider.id == provider_id)
                    .with_for_update()
                )
                if provider is None or provider.status != "connected":
                    continue
                await XeroSync(session, provider.tenant_id, provider).sync_all()
                pending = (
                    await session.execute(
                        select(AccountingWebhookEvent).where(
                            AccountingWebhookEvent.tenant_id == provider.tenant_id,
                            AccountingWebhookEvent.provider == "xero",
                            AccountingWebhookEvent.status.in_(["pending", "error"]),
                        )
                    )
                ).scalars()
                for event in pending:
                    event.status = "processed"
                    event.processed_at = datetime.utcnow()
                    event.error = None
                await session.commit()
                summary["synced"] += 1
            except Exception as exc:
                await session.rollback()
                summary["errors"] += 1
                logger.warning("accounting_scheduled_sync_failed", error=str(exc)[:300])
    return summary


async def accounting_sync_loop(stop: asyncio.Event) -> None:
    """Run after one interval and keep subsequent failures isolated."""
    logger.info("accounting_scheduler_started", tick_seconds=config.ACCOUNTING_SYNC_TICK_SECONDS)
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=config.ACCOUNTING_SYNC_TICK_SECONDS)
            break
        except TimeoutError:
            pass
        try:
            summary = await run_accounting_sync_tick()
            logger.info("accounting_sync_tick_complete", **summary)
        except Exception as exc:
            logger.exception("accounting_sync_tick_failed", error=str(exc)[:300])
