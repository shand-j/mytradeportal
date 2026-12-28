from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import write_audit_log
from app.models import Tenant, User
from app.schemas import UserRead

CURRENT_LEGAL_VERSION = "2026-11-20"


async def record_legal_acceptance(
    db: AsyncSession,
    *,
    tenant: Tenant,
    user: User | UserRead,
    plan_key: str,
    interval: str,
    price_gbp: int,
    source: str,
) -> None:
    accepted_at = datetime.now(UTC).isoformat()
    tenant.settings = {
        **tenant.settings,
        "legal_acceptance": {
            "accepted_at": accepted_at,
            "terms_accepted": True,
            "terms_version": CURRENT_LEGAL_VERSION,
            "dpa_version": CURRENT_LEGAL_VERSION,
            "privacy_version": CURRENT_LEGAL_VERSION,
            "user_id": str(user.id),
            "email": user.email,
            "plan_key": plan_key,
            "interval": interval,
            "price_gbp": price_gbp,
            "currency": "GBP",
            "vat_treatment": "not_vat_registered",
        },
    }
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=None,
        action="tenant.terms_accepted",
        entity_type="tenant",
        entity_id=tenant.id,
        payload={
            "user_id": str(user.id),
            "accepted_at": accepted_at,
            "terms_version": CURRENT_LEGAL_VERSION,
            "dpa_version": CURRENT_LEGAL_VERSION,
            "plan_key": plan_key,
            "interval": interval,
            "price_gbp": price_gbp,
            "source": source,
        },
    )
