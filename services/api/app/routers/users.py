"""Staff user management endpoints."""

import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import config as app_config
from app import paddle_client, stripe_client
from app.audit import Actions, write_audit_log
from app.dependencies import (
    ActiveUserDep,
    DbDep,
    RequireAdminDep,
    RequireManagerDep,
    TenantDep,
    _tenant_plan,
    ensure_tier_feature,
    seats_in_use,
)
from app.email import send_event_email, tenant_reply_to
from app.email_templates import staff_invite as staff_invite_template
from app.entitlements import entitlement_is_active
from app.limiter import limiter
from app.models import (
    StripeAccount,
    Subscription,
    SubscriptionEntitlement,
    Tenant,
    User,
    UserInviteToken,
)
from app.plans import Plan, next_plan_with_more_seats
from app.rls import bypass_rls_for_transaction, set_tenant_in_session
from app.routers.tenants import _revoke_tenant_tokens, _scrub_tenant_pii
from app.schemas import (
    AccountDeletionChannelDisclosure,
    AccountDeletionDisclosureRead,
    AccountDeletionRead,
    AccountDeletionRequest,
    UserCreate,
    UserInviteAccept,
    UserInviteCreate,
    UserInviteLinkRequest,
    UserRead,
    UserUpdate,
)
from app.security import get_password_hash, verify_password

router = APIRouter(prefix="/users", tags=["Users"])
logger = structlog.get_logger("api.users")

_INVITE_TOKEN_BYTES = 32


async def _set_user_tenant(db: AsyncSession, user: User) -> None:
    """Configure RLS for the authenticated user's tenant."""
    await set_tenant_in_session(db, user.tenant_id)


@router.get("", response_model=list[UserRead])
async def list_users(
    current_user: ActiveUserDep,
    db: DbDep,
) -> list[UserRead]:
    """List staff users for the current tenant."""
    await _set_user_tenant(db, current_user)
    # Explicit tenant filter on top of RLS: environments connecting as a
    # superuser (e.g. e2e compose) bypass RLS entirely.
    result = await db.execute(
        select(User).where(User.tenant_id == current_user.tenant_id).order_by(User.full_name)
    )
    return [UserRead.model_validate(u) for u in result.scalars().all()]


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(
    data: UserCreate,
    current_user: RequireAdminDep,
    db: DbDep,
) -> UserRead:
    """Create a new staff user for the current tenant (admin only)."""
    await _set_user_tenant(db, current_user)

    existing = await db.execute(
        select(User).where(User.email == data.email, User.tenant_id == current_user.tenant_id)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )

    user = User(
        tenant_id=current_user.tenant_id,
        email=data.email,
        full_name=data.full_name,
        role=data.role,
        phone=data.phone,
        password_hash=get_password_hash(data.password),
        supabase_uid=None,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return UserRead.model_validate(user)


LOCAL_ACCESS_ACKNOWLEDGEMENT = "local_access_revocation"
RETENTION_ACKNOWLEDGEMENT = "financial_record_retention"
PADDLE_ACKNOWLEDGEMENT = "paddle_cancellation"
APP_STORE_ACKNOWLEDGEMENT = "app_store_self_cancellation"
RETENTION_NOTE = (
    "Financial invoices and payment records are retained for six years as required by UK tax law."
)
LOCAL_ACCESS_DISCLOSURE = (
    "My Trade Portal access is revoked immediately for every staff and customer account. "
    "This local revocation is separate from the billing provider's subscription state."
)


async def _account_billing_state(
    db: AsyncSession, tenant_id: UUID
) -> tuple[Subscription | None, list[SubscriptionEntitlement]]:
    subscription = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant_id))
    entitlements = list(
        (
            await db.scalars(
                select(SubscriptionEntitlement).where(
                    SubscriptionEntitlement.tenant_id == tenant_id
                )
            )
        ).all()
    )
    return subscription, entitlements


def _deletion_disclosure(
    tenant: Tenant,
    subscription: Subscription | None,
    entitlements: list[SubscriptionEntitlement],
) -> AccountDeletionDisclosureRead:
    channels: list[AccountDeletionChannelDisclosure] = []
    paddle = next((row for row in entitlements if row.channel == "paddle"), None)
    paddle_is_active = paddle is not None and entitlement_is_active(paddle)
    paddle_subscription_id: str | None = None
    paddle_status = ""
    paddle_expires_at: datetime | None = None
    if paddle_is_active:
        assert paddle is not None
        paddle_subscription_id = paddle.subscription_id
        paddle_status = paddle.status
        paddle_expires_at = paddle.expires_at
    elif (
        subscription is not None
        and subscription.status in {"active", "trialing", "past_due"}
        and subscription.paddle_subscription_id
    ):
        paddle_subscription_id = subscription.paddle_subscription_id
        paddle_status = subscription.status
        paddle_expires_at = subscription.current_period_end
    if paddle_subscription_id is not None:
        channels.append(
            AccountDeletionChannelDisclosure(
                channel="paddle",
                subscription_id=paddle_subscription_id,
                status=paddle_status,
                expires_at=paddle_expires_at,
                auto_renew_enabled=None,
                acknowledgement=PADDLE_ACKNOWLEDGEMENT,
                disclosure=(
                    "The server will request immediate Paddle cancellation. If Paddle rejects "
                    "or cannot process that request, local access is still revoked and the "
                    "provider cancellation remains pending for reconciliation."
                ),
            )
        )
    app_store = next(
        (row for row in entitlements if row.channel == "app_store" and entitlement_is_active(row)),
        None,
    )
    if app_store is not None:
        renewal_note = (
            "Auto-renew is already off; paid Apple access otherwise remains until its expiry."
            if app_store.auto_renew_enabled is False
            else "Cancel the subscription separately in iOS Settings or StoreKit to stop Apple billing."
        )
        channels.append(
            AccountDeletionChannelDisclosure(
                channel="app_store",
                subscription_id=app_store.subscription_id,
                status=app_store.status,
                expires_at=app_store.expires_at,
                auto_renew_enabled=app_store.auto_renew_enabled,
                acknowledgement=APP_STORE_ACKNOWLEDGEMENT,
                disclosure=(
                    "Deleting this account does not cancel or refund an Apple subscription. "
                    + renewal_note
                ),
            )
        )
    required = [LOCAL_ACCESS_ACKNOWLEDGEMENT, RETENTION_ACKNOWLEDGEMENT]
    required.extend(channel.acknowledgement for channel in channels)
    return AccountDeletionDisclosureRead(
        tenant_id=tenant.id,
        required_acknowledgements=required,
        local_access_disclosure=LOCAL_ACCESS_DISCLOSURE,
        retention_disclosure=RETENTION_NOTE,
        billing_channels=channels,
    )


@router.get("/me/deletion-disclosure", response_model=AccountDeletionDisclosureRead)
async def get_account_deletion_disclosure(
    tenant: TenantDep,
    current_user: RequireAdminDep,
    db: DbDep,
) -> AccountDeletionDisclosureRead:
    if current_user.tenant_id != tenant.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to this tenant",
        )
    subscription, entitlements = await _account_billing_state(db, tenant.id)
    return _deletion_disclosure(tenant, subscription, entitlements)


@router.post("/me/delete", response_model=AccountDeletionRead)
async def delete_current_account(
    data: AccountDeletionRequest,
    tenant: TenantDep,
    current_user: RequireAdminDep,
    db: DbDep,
) -> AccountDeletionRead:
    if current_user.tenant_id != tenant.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to this tenant",
        )
    if data.confirm_slug != tenant.slug:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="confirm_slug does not match the tenant slug",
        )
    if not current_user.password_hash or not verify_password(
        data.password, current_user.password_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Password confirmation is required to delete this account",
        )

    subscription, entitlements = await _account_billing_state(db, tenant.id)
    disclosure = _deletion_disclosure(tenant, subscription, entitlements)
    missing_acknowledgements = set(disclosure.required_acknowledgements) - set(
        data.acknowledgements
    )
    if missing_acknowledgements:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "missing_deletion_acknowledgements",
                "missing": sorted(missing_acknowledgements),
                "disclosure_path": "/users/me/deletion-disclosure",
            },
        )

    recipient_email = current_user.email
    deleted_at = datetime.utcnow()
    paddle_ids: set[str] = set()
    if (
        subscription is not None
        and subscription.paddle_subscription_id
        and subscription.status in {"active", "trialing", "past_due"}
    ):
        paddle_ids.add(subscription.paddle_subscription_id)
    paddle_ids.update(
        row.subscription_id
        for row in entitlements
        if row.channel == "paddle" and entitlement_is_active(row)
    )
    cancelled_paddle_ids: set[str] = set()
    failed_paddle_ids: set[str] = set()
    for paddle_id in paddle_ids:
        try:
            await paddle_client.cancel_subscription(paddle_id)
            cancelled_paddle_ids.add(paddle_id)
        except Exception as exc:
            failed_paddle_ids.add(paddle_id)
            logger.warning(
                "account_deletion_paddle_cancel_failed",
                tenant_id=str(tenant.id),
                error_type=type(exc).__name__,
            )

    if subscription is not None:
        subscription.local_access_revoked_at = deleted_at
        subscription_paddle_id = subscription.paddle_subscription_id
        if subscription_paddle_id in cancelled_paddle_ids:
            subscription.status = "canceled"
            subscription.canceled_at = deleted_at
            subscription.cancellation_pending_at = None
            subscription.provider_error = None
        elif subscription_paddle_id in failed_paddle_ids:
            subscription.cancellation_pending_at = deleted_at
            subscription.provider_error = "cancellation_failed"

    active_app_store = [
        row for row in entitlements if row.channel == "app_store" and entitlement_is_active(row)
    ]
    app_store_revocation_required = any(
        row.auto_renew_enabled is not False for row in active_app_store
    )
    app_store_note = None
    if active_app_store:
        app_store_note = (
            "Apple billing is unchanged by account deletion. Cancel any renewing App Store "
            "subscription in iOS Settings or StoreKit; no Apple production API was called."
        )
        for row in active_app_store:
            logger.warning(
                "account_deletion_app_store_revocation_required",
                tenant_id=str(tenant.id),
                subscription_id=row.subscription_id,
                auto_renew_enabled=row.auto_renew_enabled,
                action="client_storekit_cancellation_required",
            )

    for entitlement in entitlements:
        entitlement.local_access_revoked_at = deleted_at
        if entitlement.channel != "paddle":
            continue
        if entitlement.subscription_id in cancelled_paddle_ids:
            entitlement.status = "canceled"
            entitlement.canceled_at = deleted_at
            entitlement.cancellation_pending_at = None
            entitlement.provider_error = None
        elif entitlement.subscription_id in failed_paddle_ids:
            entitlement.cancellation_pending_at = deleted_at
            entitlement.provider_error = "cancellation_failed"

    provider_errors = ["paddle_cancellation_failed"] if failed_paddle_ids else []
    stripe_detached = False
    stripe_account = await db.scalar(
        select(StripeAccount).where(StripeAccount.tenant_id == tenant.id)
    )
    if stripe_account is not None:
        try:
            await stripe_client.delete_connected_account(stripe_account.stripe_account_id)
            stripe_detached = True
        except Exception as exc:
            provider_errors.append("stripe_delete_failed")
            logger.warning(
                "account_deletion_stripe_delete_failed",
                tenant_id=str(tenant.id),
                error_type=type(exc).__name__,
            )
        await db.delete(stripe_account)

    tokens_revoked = await _revoke_tenant_tokens(db, tenant.id)
    counts = await _scrub_tenant_pii(db, tenant)
    tenant.is_active = False
    tenant.status = "offboarded"
    await db.flush()
    await write_audit_log(
        db,
        tenant_id=tenant.id,
        actor=current_user,
        action=Actions.TENANT_OFFBOARDED,
        entity_type="tenant",
        entity_id=tenant.id,
        payload={
            "reason": data.reason,
            "source": "in_app_account_deletion",
            "acknowledgements": sorted(set(data.acknowledgements)),
            "users_deactivated": counts["users"],
            "customers_deactivated": counts["customers"],
            "contacts_anonymised": counts["contacts"],
            "tokens_revoked": tokens_revoked,
            "paddle_subscription_cancelled": not failed_paddle_ids,
            "paddle_cancellation_pending": bool(failed_paddle_ids),
            "app_store_revocation_required": app_store_revocation_required,
            "stripe_account_detached": stripe_detached,
            "provider_errors": provider_errors,
        },
    )
    await db.commit()

    text_body = (
        "Your My Trade Portal account and business access have been deleted. "
        "Staff and customer accounts have been deactivated and personal data anonymised. "
        f"{RETENTION_NOTE}"
    )
    html_body = (
        "<p>Your My Trade Portal account and business access have been deleted.</p>"
        "<p>Staff and customer accounts have been deactivated and personal data anonymised. "
        f"{RETENTION_NOTE}</p>"
    )
    if failed_paddle_ids:
        pending_note = "Paddle cancellation could not be confirmed and remains pending provider reconciliation."
        text_body = f"{text_body}\n\n{pending_note}"
        html_body = f"{html_body}<p>{pending_note}</p>"
    if app_store_note:
        text_body = f"{text_body}\n\n{app_store_note}"
        html_body = f"{html_body}<p>{app_store_note}</p>"
    confirmation_email_sent = await send_event_email(
        to_email=recipient_email,
        subject="Your My Trade Portal account has been deleted",
        html_body=html_body,
        text_body=text_body,
        event="account_deleted",
        template="account_deleted",
        context={"tenant_id": str(tenant.id)},
    )
    return AccountDeletionRead(
        tenant_id=tenant.id,
        status=tenant.status,
        deleted_at=deleted_at,
        users_deactivated=counts["users"],
        customers_deactivated=counts["customers"],
        contacts_anonymised=counts["contacts"],
        tokens_revoked=tokens_revoked,
        paddle_subscription_cancelled=not failed_paddle_ids,
        paddle_cancellation_pending=bool(failed_paddle_ids),
        app_store_revocation_required=app_store_revocation_required,
        app_store_note=app_store_note,
        stripe_account_detached=stripe_detached,
        provider_errors=provider_errors,
        confirmation_email_sent=confirmation_email_sent,
    )


@router.get("/{user_id}", response_model=UserRead)
async def get_user(
    user_id: UUID,
    current_user: ActiveUserDep,
    db: DbDep,
) -> UserRead:
    """Get a single staff user in the current tenant."""
    await _set_user_tenant(db, current_user)
    user = await db.get(User, user_id)
    if user is None or user.tenant_id != current_user.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return UserRead.model_validate(user)


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(
    user_id: UUID,
    data: UserUpdate,
    current_user: RequireManagerDep,
    db: DbDep,
) -> UserRead:
    """Update a staff user (admin or manager)."""
    await _set_user_tenant(db, current_user)
    user = await db.get(User, user_id)
    if user is None or user.tenant_id != current_user.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if current_user.role != "admin" and user.role == "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins can update admin users",
        )

    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(user, field, value)

    await db.commit()
    await db.refresh(user)
    return UserRead.model_validate(user)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: UUID,
    current_user: RequireAdminDep,
    db: DbDep,
) -> None:
    """Delete a staff user (admin only)."""
    await _set_user_tenant(db, current_user)
    user = await db.get(User, user_id)
    if user is None or user.tenant_id != current_user.tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete your own account",
        )
    await db.delete(user)
    await db.commit()


# --- Team invites (seats-per-plan gated, passwordless acceptance) -------------


def _hash_invite_token(token: str) -> str:
    """SHA-256 the raw token; the DB only ever stores this hash."""
    return hashlib.sha256(token.encode()).hexdigest()


def _build_invite_url(request: Request, raw_token: str) -> str:
    """Build the emailed set-password link against the public landing site.

    Same base resolution as ``auth._build_reset_url`` — the landing site
    serves ``/accept-invite`` next to ``/reset-password``.
    """
    from app.config import settings as _settings

    base = (
        os.environ.get("PASSWORD_RESET_BASE_URL", "").strip()
        or _settings.app_public_url
        or str(request.base_url).rstrip("/")
    ).rstrip("/")
    return f"{base}/accept-invite?token={raw_token}"


async def _issue_invite_token(db: AsyncSession, user: User) -> str:
    """Mint an invite token and return the raw value for the email link.

    Revokes any still-valid earlier tokens for the same user so only the
    newest emailed link works. The caller commits with the rest of the
    surrounding transaction.
    """
    await db.execute(
        update(UserInviteToken)
        .where(
            UserInviteToken.user_id == user.id,
            UserInviteToken.used_at.is_(None),
            UserInviteToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    raw = secrets.token_urlsafe(_INVITE_TOKEN_BYTES)
    db.add(
        UserInviteToken(
            user_id=user.id,
            tenant_id=user.tenant_id,
            token_hash=_hash_invite_token(raw),
            expires_at=datetime.now(UTC) + timedelta(days=app_config.INVITE_TOKEN_TTL_DAYS),
        )
    )
    await db.flush()
    return raw


async def _send_invite_email(request: Request, tenant: Tenant, user: User, raw_token: str) -> None:
    """Email the invite (business name, app link, set-password link). Never raises."""
    invite_url = _build_invite_url(request, raw_token)
    subject, html, text = staff_invite_template(
        business_name=tenant.name,
        invitee_name=user.full_name.split()[0] if user.full_name else None,
        invite_url=invite_url,
        app_store_url=app_config.APP_STORE_URL,
        ttl_days=app_config.INVITE_TOKEN_TTL_DAYS,
    )
    # Account mail goes out platform-branded from the no-reply sender (see
    # ``_resend_from``), but replies should reach the inviter's inbox, not the
    # platform's — unlike password resets, an invitee replying with a question
    # is expected and useful.
    await send_event_email(
        to_email=user.email,
        subject=subject,
        html_body=html,
        text_body=text,
        event="staff_invite",
        template="staff_invite",
        reply_to=tenant_reply_to(tenant, email_event="staff_invite"),
        context={"tenant_id": str(tenant.id), "user_id": str(user.id)},
    )


async def _acquire_tenant_invite_lock(db: AsyncSession, tenant_id: UUID) -> None:
    """Serialize invite attempts for a tenant so the seat check is atomic.

    A PostgreSQL advisory lock keyed on the tenant UUID blocks concurrent
    invites from both reading the current seat count, seeing a free slot, and
    over-allocating. The lock is released automatically when the surrounding
    transaction commits or rolls back.
    """
    lock_id = tenant_id.int & 0xFFFFFFFFFFFFFFFF
    # PostgreSQL advisory locks accept a signed bigint; fold the unsigned
    # 64-bit value into the signed range so any UUID maps safely.
    if lock_id >= 0x8000000000000000:
        lock_id -= 0x10000000000000000
    await db.execute(text("SELECT pg_advisory_lock(:lock_id)"), {"lock_id": lock_id})


def _seat_limit_error(plan: Plan) -> HTTPException:
    """Structured 403 mirroring ``require_tier_feature``'s payload shape."""
    upgrade = next_plan_with_more_seats(plan)
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "detail": "seat_limit_reached",
            "current_plan": plan.key,
            "seats": plan.seats,
            "upgrade_hint": (
                f"Upgrade to {upgrade.name} for up to {upgrade.seats} users."
                if upgrade is not None
                else "Your plan already includes the most users we offer."
            ),
        },
    )


@router.post("/invite", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def invite_user(
    request: Request,
    data: UserInviteCreate,
    current_user: RequireManagerDep,
    db: DbDep,
) -> UserRead:
    """Invite a team member (admin or manager), gated on the plan's seat count.

    Creates an unactivated user (``is_active=False``, ``invited_at`` set, no
    password) in the caller's tenant and emails a single-use set-password
    link. Active users plus pending invites must stay below the plan's
    ``seats``; a tenant without a subscription counts as ``sole_trader``.
    """
    await _set_user_tenant(db, current_user)
    tenant = await db.get(Tenant, current_user.tenant_id)
    if tenant is None:  # pragma: no cover - the caller's tenant always exists
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")

    # Serialize per-tenant so concurrent invites cannot over-allocate seats or
    # create duplicate emails. The lock is released with the transaction.
    await _acquire_tenant_invite_lock(db, tenant.id)

    existing = await db.execute(
        select(User).where(
            func.lower(User.email) == data.email.strip().lower(),
            User.tenant_id == current_user.tenant_id,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )

    plan = await _tenant_plan(tenant, db)
    if await seats_in_use(db, tenant.id) >= plan.seats:
        raise _seat_limit_error(plan)
    if data.role != "engineer":
        await ensure_tier_feature(tenant, db, "roles_permissions")

    user = User(
        tenant_id=tenant.id,
        email=data.email.strip(),
        full_name=data.full_name.strip(),
        role=data.role,
        phone=data.phone,
        password_hash=None,
        is_active=False,
        invited_at=datetime.utcnow(),
    )
    db.add(user)
    await db.flush()
    raw = await _issue_invite_token(db, user)
    # Commit before emailing so the invite survives a transport failure — the
    # invitee can always fetch a fresh link from the app's login screen.
    await db.commit()
    await _send_invite_email(request, tenant, user, raw)
    logger.info(
        "staff_invite_created",
        tenant_id=str(tenant.id),
        user_id=str(user.id),
        plan=plan.key,
    )
    return UserRead.model_validate(user)


@router.post("/invite/magic-link")
@limiter.limit("5/hour")
async def request_invite_magic_link(
    request: Request,
    data: UserInviteLinkRequest,
    db: DbDep,
) -> dict[str, str]:
    """Email a fresh invite set-password link to a pending invitee.

    Pre-auth endpoint called from the app's login screen ("Been invited?").
    Responds with the same generic message whether or not a pending invite
    exists, so it cannot be used to enumerate accounts. Re-issuing revokes
    the user's earlier invite tokens.
    """
    generic = {"detail": "If that email has a pending invite, a new link is on its way."}

    email = data.email.strip().lower()
    # The lookup runs before any tenant context exists (the invitee does not
    # know their tenant), so it must bypass RLS — same pattern as the
    # bare-domain login email lookup. Only pending invites match and the
    # response is generic either way, so nothing is disclosed.
    await bypass_rls_for_transaction(db)
    result = await db.execute(
        select(User)
        .where(
            func.lower(User.email) == email,
            User.is_active.is_(False),
            User.invited_at.isnot(None),
        )
        .order_by(User.created_at.desc())
    )
    user = result.scalars().first()
    if user is None:
        return generic
    tenant = await db.get(Tenant, user.tenant_id)
    if tenant is None or not tenant.is_active:
        return generic

    raw = await _issue_invite_token(db, user)
    await db.commit()
    await _send_invite_email(request, tenant, user, raw)
    logger.info("staff_invite_link_resent", tenant_id=str(tenant.id), user_id=str(user.id))
    return generic


_INVITE_INVALID_401 = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired invite link"
)


@router.post("/accept-invite")
@limiter.limit("10/hour")
async def accept_invite(
    request: Request,
    data: UserInviteAccept,
    db: DbDep,
) -> dict[str, str]:
    """Set a password and activate an invited account (single-use token).

    Pre-auth endpoint: unknown, expired, revoked and already-used tokens all
    fail with the same 401 so the endpoint never confirms a token exists. On
    success the invitee logs in with email + password (no session is issued
    here — the client returns to the login screen with the email pre-filled).
    """
    await bypass_rls_for_transaction(db)
    record = await db.scalar(
        select(UserInviteToken).where(UserInviteToken.token_hash == _hash_invite_token(data.token))
    )
    if (
        record is None
        or record.used_at is not None
        or record.revoked_at is not None
        or record.expires_at < datetime.now(UTC)
    ):
        raise _INVITE_INVALID_401

    user = await db.get(User, record.user_id)
    if user is None or user.is_active or user.invited_at is None:
        raise _INVITE_INVALID_401

    user.password_hash = get_password_hash(data.password)
    if data.full_name:
        user.full_name = data.full_name.strip()
    user.is_active = True
    user.invited_at = None
    record.used_at = datetime.now(UTC)
    # Defence in depth: retire any other outstanding tokens for the account.
    await db.execute(
        update(UserInviteToken)
        .where(
            UserInviteToken.user_id == user.id,
            UserInviteToken.used_at.is_(None),
            UserInviteToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    await db.commit()
    logger.info("staff_invite_accepted", tenant_id=str(record.tenant_id), user_id=str(user.id))
    return {"detail": "Invite accepted", "email": user.email}
