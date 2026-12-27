"""In-app admin account deletion and retention tests."""

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from app.limiter import limiter
from app.models import (
    AuditLog,
    Communication,
    Contact,
    Customer,
    CustomerPortalToken,
    Invoice,
    Job,
    MediaAsset,
    Notification,
    PasswordResetToken,
    Property,
    Quote,
    QuoteRequest,
    StripeAccount,
    Subscription,
    SubscriptionEntitlement,
    Tenant,
    User,
)
from app.portal_links import issue_portal_token
from app.rls import bypass_rls_in_session, set_tenant_in_session
from app.routers.customer_portal import (
    CustomerDeletionMediaError,
    _anonymise_customer_data,
    _customer_invoice_read,
    _get_customer_invoice,
    _get_customer_quote,
    _link_quote_requests_by_contact,
    _portal_invoice_payment_url,
    _resolve_active_tenant,
    accept_quote,
    create_customer_appointment,
    delete_current_customer,
    get_my_invoice,
    list_my_appointments,
    list_my_invoices,
    pay_my_invoice,
    reject_quote,
)
from app.schemas import AppointmentCreate, CustomerDeletionRequest, CustomerQuoteAccept
from app.security import create_access_token, get_password_hash
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.asyncio

DELETE_URL = "/users/me/delete"
PASSWORD = "admin-password-123"


def _tenant_id(client: AsyncClient) -> UUID:
    return UUID(client.headers["X-Tenant-ID"])


def _payload(tenant: Tenant, password: str = PASSWORD) -> dict[str, object]:
    return {
        "password": password,
        "confirm_slug": tenant.slug,
        "reason": "Closing the business",
        "acknowledgements": [
            "local_access_revocation",
            "financial_record_retention",
            "paddle_cancellation",
            "app_store_self_cancellation",
        ],
    }


def _noop_s3_client() -> object:
    class Client:
        def delete_object(self, **kwargs: Any) -> None:
            pass

    return Client()


async def _seed_customer_and_invoice(db: AsyncSession, tenant: Tenant) -> dict[str, UUID]:
    contact = Contact(
        tenant_id=tenant.id,
        name="Deletion Customer",
        email="customer@example.com",
        phone="07123456789",
        postcode="SW1A 1AA",
        notes="Private note",
    )
    db.add(contact)
    await db.flush()
    customer = Customer(
        tenant_id=tenant.id,
        contact_id=contact.id,
        email="customer@example.com",
        full_name="Deletion Customer",
        password_hash=get_password_hash("customer-password-123"),
        is_active=True,
    )
    db.add(customer)
    await db.flush()
    invoice = Invoice(
        tenant_id=tenant.id,
        contact_id=contact.id,
        invoice_number=f"INV-{uuid4().hex[:8]}",
        status="sent",
        issue_date=datetime.utcnow(),
        due_date=datetime.utcnow() + timedelta(days=14),
        subtotal=Decimal("100.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
    )
    db.add(invoice)
    await db.flush()
    db.add(
        CustomerPortalToken(
            customer_id=customer.id,
            tenant_id=tenant.id,
            token_hash=uuid4().hex * 2,
            expires_at=datetime.now(UTC) + timedelta(days=7),
        )
    )
    await db.commit()
    return {"contact": contact.id, "customer": customer.id, "invoice": invoice.id}


async def test_account_deletion_requires_auth(client: AsyncClient) -> None:
    response = await client.post(
        DELETE_URL, json={"password": "anything", "confirm_slug": "anything"}
    )
    assert response.status_code == 401


async def test_account_deletion_requires_admin_role(client: AsyncClient, db: AsyncSession) -> None:
    tenant = Tenant(
        slug=f"delete-engineer-{uuid4().hex[:8]}",
        name="Engineer Co",
        settings={"beta_comped": True},
    )
    db.add(tenant)
    await db.flush()
    await set_tenant_in_session(db, tenant.id)
    engineer = User(
        tenant_id=tenant.id,
        email="engineer@example.com",
        full_name="Engineer",
        role="engineer",
        password_hash=get_password_hash("engineer-password-123"),
        is_active=True,
    )
    db.add(engineer)
    await db.commit()
    login = await client.post(
        "/auth/login",
        headers={"host": f"{tenant.slug}.localhost"},
        json={"email": engineer.email, "password": "engineer-password-123"},
    )
    assert login.status_code == 200
    client.headers["X-Tenant-ID"] = str(tenant.id)

    response = await client.post(DELETE_URL, json=_payload(tenant, "engineer-password-123"))

    assert response.status_code == 403
    assert tenant.is_active is True


async def test_expired_account_can_read_disclosure_and_delete(
    uncomped_admin_client: AsyncClient, db: AsyncSession
) -> None:
    tenant = await db.get(Tenant, _tenant_id(uncomped_admin_client))
    assert tenant is not None
    db.add(Subscription(tenant_id=tenant.id, plan_key="pro", status="trial_expired"))
    await db.commit()

    disclosure = await uncomped_admin_client.get("/users/me/deletion-disclosure")
    assert disclosure.status_code == 200

    response = await uncomped_admin_client.post(DELETE_URL, json=_payload(tenant))

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "offboarded"
    assert tenant.is_active is False


async def test_account_deletion_requires_current_password(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    tenant = await db.get(Tenant, _tenant_id(admin_client))
    assert tenant is not None

    response = await admin_client.post(DELETE_URL, json=_payload(tenant, "wrong-password"))

    assert response.status_code == 401
    assert tenant.is_active is True
    user = await db.scalar(select(User).where(User.tenant_id == tenant.id))
    assert user is not None and user.is_active is True


async def test_account_deletion_requires_matching_tenant_slug(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    tenant = await db.get(Tenant, _tenant_id(admin_client))
    assert tenant is not None
    payload = _payload(tenant)
    payload["confirm_slug"] = "not-the-tenant"

    response = await admin_client.post(DELETE_URL, json=payload)

    assert response.status_code == 400
    assert tenant.is_active is True


async def test_account_deletion_disclosure_is_channel_specific(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    tenant = await db.get(Tenant, _tenant_id(admin_client))
    assert tenant is not None
    db.add_all(
        [
            SubscriptionEntitlement(
                tenant_id=tenant.id,
                channel="paddle",
                product_id="pro_mtp_pro",
                plan_key="pro",
                subscription_id="sub_disclosure",
                status="active",
                expires_at=datetime.utcnow() + timedelta(days=30),
                event_id=str(uuid4()),
                raw_event_json={},
            ),
            SubscriptionEntitlement(
                tenant_id=tenant.id,
                channel="app_store",
                product_id="uk.co.mytradeportal.pro",
                plan_key="pro",
                subscription_id="1000000000000001",
                status="active",
                auto_renew_enabled=False,
                expires_at=datetime.utcnow() + timedelta(days=30),
                event_id=str(uuid4()),
                raw_event_json={},
            ),
        ]
    )
    await db.commit()

    response = await admin_client.get("/users/me/deletion-disclosure")

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body["required_acknowledgements"]) == {
        "local_access_revocation",
        "financial_record_retention",
        "paddle_cancellation",
        "app_store_self_cancellation",
    }
    channels = {row["channel"]: row for row in body["billing_channels"]}
    assert channels["paddle"]["subscription_id"] == "sub_disclosure"
    assert channels["app_store"]["auto_renew_enabled"] is False
    assert "already off" in channels["app_store"]["disclosure"]


async def test_account_deletion_rejects_missing_billing_acknowledgement(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant = await db.get(Tenant, _tenant_id(admin_client))
    assert tenant is not None
    db.add(
        SubscriptionEntitlement(
            tenant_id=tenant.id,
            channel="app_store",
            product_id="uk.co.mytradeportal.pro",
            plan_key="pro",
            subscription_id="1000000000000001",
            status="active",
            auto_renew_enabled=True,
            expires_at=datetime.utcnow() + timedelta(days=30),
            event_id=str(uuid4()),
            raw_event_json={},
        )
    )
    await db.commit()
    payload = _payload(tenant)
    payload["acknowledgements"] = ["local_access_revocation", "financial_record_retention"]
    stripe_delete = AsyncMock()
    monkeypatch.setattr("app.routers.users.stripe_client.delete_connected_account", stripe_delete)

    response = await admin_client.post(DELETE_URL, json=payload)

    assert response.status_code == 400
    assert response.json()["detail"]["missing"] == ["app_store_self_cancellation"]
    stripe_delete.assert_not_awaited()
    assert tenant.is_active is True


async def test_paddle_account_deletion_anonymises_and_retains_financial_records(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant = await db.get(Tenant, _tenant_id(admin_client))
    assert tenant is not None
    ids = await _seed_customer_and_invoice(db, tenant)
    db.add(
        Subscription(
            tenant_id=tenant.id,
            plan_key="pro",
            status="active",
            paddle_subscription_id="sub_delete_paddle",
        )
    )
    db.add(
        SubscriptionEntitlement(
            tenant_id=tenant.id,
            channel="paddle",
            product_id="pro_mtp_pro",
            plan_key="pro",
            subscription_id="sub_delete_paddle",
            status="active",
            expires_at=datetime.utcnow() + timedelta(days=30),
            event_id=str(uuid4()),
            raw_event_json={},
        )
    )
    db.add(
        StripeAccount(
            tenant_id=tenant.id,
            stripe_account_id=f"acct_{uuid4().hex[:12]}",
        )
    )
    await db.commit()
    cancel = AsyncMock()
    stripe_delete = AsyncMock()
    email = AsyncMock(return_value=True)
    monkeypatch.setattr("app.routers.users.paddle_client.cancel_subscription", cancel)
    monkeypatch.setattr("app.routers.users.stripe_client.delete_connected_account", stripe_delete)
    monkeypatch.setattr("app.routers.users.send_event_email", email)

    response = await admin_client.post(DELETE_URL, json=_payload(tenant))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "offboarded"
    assert body["users_deactivated"] == 1
    assert body["customers_deactivated"] == 1
    assert body["contacts_anonymised"] == 1
    assert body["paddle_subscription_cancelled"] is True
    assert body["paddle_cancellation_pending"] is False
    assert body["provider_errors"] == []
    assert body["app_store_revocation_required"] is False
    assert body["stripe_account_detached"] is True
    assert body["confirmation_email_sent"] is True
    cancel.assert_awaited_once_with("sub_delete_paddle")
    stripe_delete.assert_awaited_once()
    assert email.call_args.kwargs["to_email"] == "admin@test.local"
    assert "six years" in email.call_args.kwargs["text_body"]

    await db.refresh(tenant)
    assert tenant.is_active is False
    assert tenant.status == "offboarded"
    user = await db.scalar(select(User).where(User.tenant_id == tenant.id))
    assert user is not None
    assert user.is_active is False
    assert user.email.endswith("@offboarded.invalid")
    assert user.password_hash is None
    contact = await db.get(Contact, ids["contact"])
    assert contact is not None
    assert contact.name == "Former customer"
    assert contact.email is None
    customer = await db.get(Customer, ids["customer"])
    assert customer is not None
    assert customer.is_active is False
    assert customer.email.endswith("@offboarded.invalid")
    invoice = await db.get(Invoice, ids["invoice"])
    assert invoice is not None
    assert invoice.total == Decimal("120.00")
    portal_token = await db.scalar(
        select(CustomerPortalToken).where(CustomerPortalToken.tenant_id == tenant.id)
    )
    assert portal_token is not None and portal_token.revoked_at is not None
    entitlement = await db.scalar(
        select(SubscriptionEntitlement).where(SubscriptionEntitlement.tenant_id == tenant.id)
    )
    assert entitlement is not None and entitlement.status == "canceled"
    assert entitlement.local_access_revoked_at is not None
    assert entitlement.cancellation_pending_at is None
    assert entitlement.provider_error is None
    assert (
        await db.scalar(select(StripeAccount).where(StripeAccount.tenant_id == tenant.id)) is None
    )


async def test_app_store_account_deletion_requires_separate_storekit_cancellation(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant = await db.get(Tenant, _tenant_id(admin_client))
    assert tenant is not None
    db.add(
        SubscriptionEntitlement(
            tenant_id=tenant.id,
            channel="app_store",
            product_id="uk.co.mytradeportal.pro",
            plan_key="pro",
            subscription_id="1000000000000001",
            status="active",
            expires_at=datetime.utcnow() + timedelta(days=30),
            event_id=str(uuid4()),
            raw_event_json={},
        )
    )
    await db.commit()
    cancel = AsyncMock()
    email = AsyncMock(return_value=True)
    monkeypatch.setattr("app.routers.users.paddle_client.cancel_subscription", cancel)
    monkeypatch.setattr("app.routers.users.send_event_email", email)

    response = await admin_client.post(DELETE_URL, json=_payload(tenant))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["app_store_revocation_required"] is True
    assert "StoreKit" in body["app_store_note"]
    assert "no Apple production API was called" in body["app_store_note"]
    cancel.assert_not_awaited()
    assert "StoreKit" in email.call_args.kwargs["text_body"]
    entitlement = await db.scalar(
        select(SubscriptionEntitlement).where(SubscriptionEntitlement.tenant_id == tenant.id)
    )
    assert entitlement is not None and entitlement.status == "active"
    assert entitlement.canceled_at is None
    assert entitlement.local_access_revoked_at is not None


async def test_account_deletion_continues_when_paddle_and_email_fail(
    admin_client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant = await db.get(Tenant, _tenant_id(admin_client))
    assert tenant is not None
    db.add(
        Subscription(
            tenant_id=tenant.id,
            plan_key="pro",
            status="active",
            paddle_subscription_id="sub_delete_provider_outage",
        )
    )
    db.add(
        SubscriptionEntitlement(
            tenant_id=tenant.id,
            channel="paddle",
            product_id="pro_mtp_pro",
            plan_key="pro",
            subscription_id="sub_delete_provider_outage",
            status="active",
            expires_at=datetime.utcnow() + timedelta(days=30),
            event_id=str(uuid4()),
            raw_event_json={},
        )
    )
    await db.commit()
    cancel = AsyncMock(side_effect=RuntimeError("Paddle unavailable"))
    monkeypatch.setattr("app.routers.users.paddle_client.cancel_subscription", cancel)
    monkeypatch.setattr("app.routers.users.send_event_email", AsyncMock(return_value=False))

    response = await admin_client.post(DELETE_URL, json=_payload(tenant))

    assert response.status_code == 200, response.text
    assert response.json()["paddle_subscription_cancelled"] is False
    assert response.json()["paddle_cancellation_pending"] is True
    assert response.json()["provider_errors"] == ["paddle_cancellation_failed"]
    assert response.json()["confirmation_email_sent"] is False
    await db.refresh(tenant)
    assert tenant.is_active is False
    user = await db.scalar(select(User).where(User.tenant_id == tenant.id))
    assert user is not None and user.is_active is False
    subscription = await db.scalar(select(Subscription).where(Subscription.tenant_id == tenant.id))
    assert subscription is not None and subscription.status == "active"
    assert subscription.local_access_revoked_at is not None
    assert subscription.cancellation_pending_at is not None
    assert subscription.provider_error == "cancellation_failed"
    entitlement = await db.scalar(
        select(SubscriptionEntitlement).where(SubscriptionEntitlement.tenant_id == tenant.id)
    )
    assert entitlement is not None and entitlement.status == "active"
    assert entitlement.local_access_revoked_at is not None
    assert entitlement.cancellation_pending_at is not None
    assert entitlement.provider_error == "cancellation_failed"


async def _register_customer(
    client: AsyncClient, db: AsyncSession, *, slug: str
) -> tuple[Tenant, Customer, str]:
    tenant = Tenant(slug=slug, name="Customer Deletion Co")
    db.add(tenant)
    await db.commit()
    email = f"customer-{uuid4().hex[:8]}@example.com"
    registration = await client.post(
        "/customer/register",
        json={
            "slug": slug,
            "full_name": "Delete Me",
            "email": email,
            "phone": "07123456789",
            "password": "customer-password-123",
        },
    )
    assert registration.status_code == 201, registration.text
    await set_tenant_in_session(db, tenant.id)
    customer = await db.scalar(select(Customer).where(Customer.email == email))
    assert customer is not None
    return tenant, customer, registration.json()["accessToken"]


async def test_customer_self_service_deletion_revokes_access_and_anonymises_account(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, token = await _register_customer(
        client, db, slug=f"customer-delete-{uuid4().hex[:8]}"
    )
    customer_id = customer.id
    db.add(
        CustomerPortalToken(
            customer_id=customer.id,
            tenant_id=tenant.id,
            token_hash=uuid4().hex * 2,
            expires_at=datetime.now(UTC) + timedelta(days=7),
        )
    )
    db.add(
        PasswordResetToken(
            tenant_id=tenant.id,
            owner_type="customer",
            owner_id=customer.id,
            token_hash=uuid4().hex * 2,
            expires_at=datetime.utcnow() + timedelta(hours=1),
        )
    )
    await db.commit()
    email = AsyncMock(return_value=True)
    monkeypatch.setattr("app.routers.customer_portal.send_event_email", email)
    auth = {"Authorization": f"Bearer {token}"}

    disclosure = await client.get("/customer/me/deletion-disclosure", headers=auth)
    assert disclosure.status_code == 200
    assert disclosure.json()["required_acknowledgements"] == ["financial_record_retention"]
    assert "related job records" in disclosure.json()["retention_disclosure"]
    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "password": "customer-password-123",
            "acknowledgements": ["financial_record_retention"],
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["customer_id"] == str(customer_id)
    assert response.json()["tokens_revoked"] == 3
    assert response.json()["confirmation_email_sent"] is True
    await db.refresh(customer)
    assert customer.is_active is False
    assert customer.email == f"deleted-{customer_id}@deleted.invalid"
    assert customer.full_name == "Former customer"
    assert customer.phone is None
    assert customer.password_hash is None
    await db.refresh(tenant)
    assert tenant.is_active is True
    portal_tokens = list(
        (
            await db.scalars(
                select(CustomerPortalToken).where(CustomerPortalToken.customer_id == customer_id)
            )
        ).all()
    )
    assert len(portal_tokens) == 2
    assert all(portal_token.revoked_at is not None for portal_token in portal_tokens)
    reset_token = await db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.owner_id == customer_id)
    )
    assert reset_token is not None and reset_token.used_at is not None
    old_session = await client.get("/customer/me", headers=auth)
    assert old_session.status_code == 401


async def test_passwordless_customer_deletion_requires_verification_secret(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant = Tenant(slug=f"customer-delete-{uuid4().hex[:8]}", name="Passwordless Co")
    db.add(tenant)
    await db.flush()
    await set_tenant_in_session(db, tenant.id)
    customer = Customer(
        tenant_id=tenant.id,
        email="passwordless@example.com",
        full_name="Passwordless Customer",
        password_hash=None,
        is_active=True,
    )
    db.add(customer)
    await db.flush()
    portal_token = CustomerPortalToken(
        customer_id=customer.id,
        tenant_id=tenant.id,
        token_hash=uuid4().hex * 2,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db.add(portal_token)
    await db.commit()
    token = create_access_token(
        customer.id,
        tenant.id,
        role="customer",
        email=customer.email,
        subject_type="customer",
    )
    auth = {"Authorization": f"Bearer {token}"}

    # Without a verification secret the deletion is blocked.
    blocked = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "acknowledgements": ["financial_record_retention"],
        },
    )
    assert blocked.status_code == 400
    assert blocked.json()["detail"]["code"] == "fresh_mailbox_verification_required"

    # Request a fresh verification secret.
    email = AsyncMock(return_value=True)
    monkeypatch.setattr("app.routers.customer_portal.send_event_email", email)
    requested = await client.post("/customer/me/request-deletion-verification", headers=auth)
    assert requested.status_code == 200
    email.assert_awaited_once()
    text_body = email.call_args.kwargs["text_body"]
    secret = text_body.split("Your verification code is: ")[1].split("\n")[0]
    monkeypatch.undo()

    # Re-requesting revokes the earlier secret.
    email2 = AsyncMock(return_value=True)
    monkeypatch.setattr("app.routers.customer_portal.send_event_email", email2)
    await client.post("/customer/me/request-deletion-verification", headers=auth)
    email2.assert_awaited_once()
    text_body2 = email2.call_args.kwargs["text_body"]
    secret2 = text_body2.split("Your verification code is: ")[1].split("\n")[0]
    monkeypatch.undo()

    # The first secret is now revoked.
    with pytest.raises(HTTPException) as exc_info:
        await delete_current_customer(
            CustomerDeletionRequest(
                confirm_email=customer.email,
                verification_secret=secret,
                acknowledgements=["financial_record_retention"],
            ),
            customer,
            db,
        )
    assert exc_info.value.status_code == 401

    # Deleting with the current secret succeeds and clears the session.
    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )
    monkeypatch.setattr("app.routers.files.s3_client", _noop_s3_client)
    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "verification_secret": secret2,
            "acknowledgements": ["financial_record_retention"],
        },
    )
    assert response.status_code == 200, response.text
    await db.refresh(customer)
    assert customer.is_active is False
    monkeypatch.undo()
    old_session = await client.get("/customer/me", headers=auth)
    assert old_session.status_code == 401


async def _passwordless_customer_setup(
    client: AsyncClient, db: AsyncSession
) -> tuple[Tenant, Customer, str, dict[str, str]]:
    tenant = Tenant(slug=f"customer-delete-{uuid4().hex[:8]}", name="Passwordless Co")
    db.add(tenant)
    await db.flush()
    await set_tenant_in_session(db, tenant.id)
    customer = Customer(
        tenant_id=tenant.id,
        email="passwordless@example.com",
        full_name="Passwordless Customer",
        password_hash=None,
        is_active=True,
    )
    db.add(customer)
    await db.flush()
    token = create_access_token(
        customer.id,
        tenant.id,
        role="customer",
        email=customer.email,
        subject_type="customer",
    )
    return tenant, customer, token, {"Authorization": f"Bearer {token}"}


async def test_passwordless_deletion_rejects_wrong_purpose_token(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, customer, _, auth = await _passwordless_customer_setup(client, db)

    # Issue a normal magic-link token, not a deletion verification token.
    wrong_secret = await issue_portal_token(db, customer, next_path="/quote-requests")
    await db.commit()

    monkeypatch.setattr("app.routers.files.s3_client", _noop_s3_client)
    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "verification_secret": wrong_secret,
            "acknowledgements": ["financial_record_retention"],
        },
    )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_verification_secret"


async def test_passwordless_deletion_rejects_expired_token(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, customer, _, auth = await _passwordless_customer_setup(client, db)

    expired_secret = await issue_portal_token(
        db, customer, next_path="/me/delete", ttl=timedelta(seconds=-1)
    )
    await db.commit()

    monkeypatch.setattr("app.routers.files.s3_client", _noop_s3_client)
    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "verification_secret": expired_secret,
            "acknowledgements": ["financial_record_retention"],
        },
    )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "invalid_verification_secret"


async def test_passwordless_deletion_rejects_replayed_token(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, customer, _, auth = await _passwordless_customer_setup(client, db)

    secret = await issue_portal_token(db, customer, next_path="/me/delete")
    await db.commit()

    monkeypatch.setattr("app.routers.files.s3_client", _noop_s3_client)
    first = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "verification_secret": secret,
            "acknowledgements": ["financial_record_retention"],
        },
    )
    assert first.status_code == 200

    replay = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "verification_secret": secret,
            "acknowledgements": ["financial_record_retention"],
        },
    )
    # After the first deletion the customer email is anonymised, so the replay
    # fails on confirm_email (400) or on the now-revoked secret (401).
    assert replay.status_code in (400, 401)


async def test_passwordless_deletion_token_consumes_once_under_concurrency(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.database import AsyncSessionLocal

    tenant_id: UUID | None = None
    customer_id: UUID | None = None

    async with AsyncSessionLocal() as setup_session:
        await bypass_rls_in_session(setup_session)
        tenant = Tenant(slug=f"concurrent-delete-{uuid4().hex[:8]}", name="Concurrent Co")
        setup_session.add(tenant)
        await setup_session.flush()
        await set_tenant_in_session(setup_session, tenant.id)
        customer = Customer(
            tenant_id=tenant.id,
            email="concurrent@example.com",
            full_name="Concurrent Customer",
            password_hash=None,
            is_active=True,
        )
        setup_session.add(customer)
        await setup_session.flush()
        tenant_id = tenant.id
        customer_id = customer.id
        secret = await issue_portal_token(setup_session, customer, next_path="/me/delete")
        await setup_session.commit()

    assert tenant_id is not None
    assert customer_id is not None

    monkeypatch.setattr("app.routers.files.s3_client", _noop_s3_client)
    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )

    async def _attempt() -> int:
        async with AsyncSessionLocal() as session:
            await set_tenant_in_session(session, tenant_id)
            fresh_customer = await session.get(Customer, customer_id)
            assert fresh_customer is not None
            try:
                await delete_current_customer(
                    CustomerDeletionRequest(
                        confirm_email=fresh_customer.email,
                        verification_secret=secret,
                        acknowledgements=["financial_record_retention"],
                    ),
                    fresh_customer,
                    session,
                )
            except HTTPException as exc:
                return exc.status_code
            await session.commit()
            return 200

    try:
        statuses = await asyncio.gather(_attempt(), _attempt())
        assert sorted(statuses) == [200, 401]

        async with AsyncSessionLocal() as session:
            await set_tenant_in_session(session, tenant_id)
            final_customer = await session.get(Customer, customer_id)
            assert final_customer is not None
            assert final_customer.is_active is False
    finally:
        async with AsyncSessionLocal() as cleanup_session:
            await bypass_rls_in_session(cleanup_session)
            await cleanup_session.execute(
                delete(CustomerPortalToken).where(CustomerPortalToken.customer_id == customer_id)
            )
            await cleanup_session.execute(delete(Customer).where(Customer.id == customer_id))
            await cleanup_session.execute(delete(Tenant).where(Tenant.id == tenant_id))
            await cleanup_session.commit()


async def test_customer_deletion_requires_password_and_retention_acknowledgement(
    client: AsyncClient, db: AsyncSession
) -> None:
    _, customer, token = await _register_customer(
        client, db, slug=f"customer-delete-{uuid4().hex[:8]}"
    )
    auth = {"Authorization": f"Bearer {token}"}
    url = "/customer/me/delete"

    wrong_password = await client.post(
        url,
        headers=auth,
        json={
            "confirm_email": customer.email,
            "password": "wrong-password",
            "acknowledgements": ["financial_record_retention"],
        },
    )
    missing_acknowledgement = await client.post(
        url,
        headers=auth,
        json={"confirm_email": customer.email, "password": "customer-password-123"},
    )

    assert wrong_password.status_code == 401
    assert missing_acknowledgement.status_code == 400
    assert missing_acknowledgement.json()["detail"]["missing"] == ["financial_record_retention"]
    await db.refresh(customer)
    assert customer.is_active is True


async def test_customer_deletion_rejects_mismatched_confirm_email(
    client: AsyncClient, db: AsyncSession
) -> None:
    _, customer, _token = await _register_customer(
        client, db, slug=f"customer-delete-email-{uuid4().hex[:8]}"
    )
    data = CustomerDeletionRequest(
        confirm_email="not-the-customer@example.com",
        password="customer-password-123",
        acknowledgements=["financial_record_retention"],
    )
    with pytest.raises(HTTPException) as exc_info:
        await delete_current_customer(data, customer, db)
    assert exc_info.value.status_code == 400
    assert "confirm_email" in str(exc_info.value.detail)


async def test_customer_deletion_requires_auth(client: AsyncClient) -> None:
    response = await client.post(
        "/customer/me/delete",
        json={
            "confirm_email": "customer@example.com",
            "acknowledgements": ["financial_record_retention"],
        },
    )
    assert response.status_code == 401


async def _seed_customer_pii(
    db: AsyncSession,
    tenant: Tenant,
    customer: Customer,
    *,
    with_accepted_quote: bool = True,
    with_job: bool = True,
) -> dict[str, UUID]:
    """Create a full set of customer PII for deletion regression tests."""
    contact = Contact(
        tenant_id=tenant.id,
        name="Deletion Customer",
        email="customer@example.com",
        phone="07123456789",
        postcode="SW1A 1AA",
        notes="Private note",
    )
    db.add(contact)
    await db.flush()
    customer.contact_id = contact.id

    prop = Property(
        tenant_id=tenant.id,
        customer_id=customer.id,
        address="1 High Street",
        postcode="SW1A 1AA",
        lat=Decimal("51.5014"),
        lng=Decimal("-0.1419"),
        notes="Ring the bell",
    )
    db.add(prop)
    await db.flush()

    quote_request = QuoteRequest(
        tenant_id=tenant.id,
        customer_id=customer.id,
        contact_id=contact.id,
        property_id=prop.id,
        source="web_form",
        raw_text="Replace the consumer unit in the kitchen",
        structured_data={"circuits": "8", "faults": "Old fuse wire"},
        ai_extracted_summary="Consumer unit replacement",
        media_urls=["https://cdn.example.com/qr-photo.jpg"],
        preferred_dates=[{"date": "2026-12-26", "window": "morning"}],
        triage_flags=["electrical_safety"],
        ai_confidence=Decimal("0.9234"),
    )
    db.add(quote_request)
    await db.flush()

    communication = Communication(
        tenant_id=tenant.id,
        contact_id=contact.id,
        quote_request_id=quote_request.id,
        channel="in_app",
        sender_role="customer",
        subject="More details",
        body="The consumer unit is under the stairs",
        ai_metadata={"extracted_facts": ["under stairs"]},
    )
    db.add(communication)

    notification = Notification(
        tenant_id=tenant.id,
        recipient_type="customer",
        recipient_id=customer.id,
        type="quote_ready",
        title="Your quote is ready",
        body="Please review your quote",
        link="/quote/abc123",
    )
    db.add(notification)

    qr_media = MediaAsset(
        tenant_id=tenant.id,
        quote_request_id=quote_request.id,
        file_url="https://cdn.example.com/qr-photo.jpg",
        file_key="quote-requests/qr-photo.jpg",
        mime_type="image/jpeg",
        size_bytes=1024,
    )
    db.add(qr_media)
    await db.flush()

    result: dict[str, UUID] = {
        "contact": contact.id,
        "property": prop.id,
        "quote_request": quote_request.id,
        "communication": communication.id,
        "notification": notification.id,
        "qr_media": qr_media.id,
    }

    if with_accepted_quote:
        quote = Quote(
            tenant_id=tenant.id,
            contact_id=contact.id,
            quote_request_id=quote_request.id,
            title="Consumer unit replacement",
            status="approved",
            subtotal=Decimal("500.00"),
            vat_amount=Decimal("100.00"),
            total=Decimal("600.00"),
        )
        db.add(quote)
        await db.flush()

        quote_media = MediaAsset(
            tenant_id=tenant.id,
            quote_id=quote.id,
            file_url="https://cdn.example.com/quote-photo.jpg",
            file_key="quotes/quote-photo.jpg",
            mime_type="image/jpeg",
            size_bytes=2048,
        )
        db.add(quote_media)
        await db.flush()
        result["quote"] = quote.id
        result["quote_media"] = quote_media.id

        if with_job:
            job = Job(
                tenant_id=tenant.id,
                contact_id=contact.id,
                quote_id=quote.id,
                title="Consumer unit replacement",
                status="scheduled",
                address="1 High Street",
                postcode="SW1A 1AA",
            )
            db.add(job)
            await db.flush()

            job_media = MediaAsset(
                tenant_id=tenant.id,
                job_id=job.id,
                file_url="https://cdn.example.com/job-photo.jpg",
                file_key="jobs/job-photo.jpg",
                mime_type="image/jpeg",
                size_bytes=3072,
            )
            db.add(job_media)
            await db.flush()
            result["job"] = job.id
            result["job_media"] = job_media.id

    await db.commit()
    return result


async def test_customer_deletion_anonymises_quote_request_and_communication(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, token = await _register_customer(
        client, db, slug=f"customer-delete-pii-{uuid4().hex[:8]}"
    )
    ids = await _seed_customer_pii(db, tenant, customer, with_accepted_quote=False)
    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )
    monkeypatch.setattr("app.routers.files.s3_client", _noop_s3_client)
    auth = {"Authorization": f"Bearer {token}"}

    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "password": "customer-password-123",
            "acknowledgements": ["financial_record_retention"],
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["quote_requests_anonymised"] == 1
    assert body["communications_anonymised"] == 1
    assert body["notifications_deleted"] == 1
    assert body["media_assets_deleted"] == 1
    assert body["media_objects_failed"] == 0

    qr = await db.get(QuoteRequest, ids["quote_request"])
    assert qr is not None
    assert qr.raw_text is None
    assert qr.structured_data == {}
    assert qr.ai_extracted_summary is None
    assert qr.media_urls == []
    assert qr.preferred_dates == []
    assert qr.triage_flags == []
    assert qr.ai_confidence is None

    comm = await db.get(Communication, ids["communication"])
    assert comm is not None
    assert comm.subject is None
    assert comm.body is None
    assert comm.ai_metadata == {}

    notif = await db.get(Notification, ids["notification"])
    assert notif is None


async def test_customer_deletion_preserves_financial_media_and_deletes_non_financial_request_media(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, token = await _register_customer(
        client, db, slug=f"customer-delete-media-{uuid4().hex[:8]}"
    )
    ids = await _seed_customer_pii(db, tenant, customer)

    # A second quote request with no financial quote is non-record media and
    # must be deleted, distinguishing it from request-linked media behind an
    # accepted/invoiced quote.
    second_qr = QuoteRequest(
        tenant_id=tenant.id,
        customer_id=customer.id,
        contact_id=ids["contact"],
        property_id=ids["property"],
        source="web_form",
        raw_text="Extra socket in the garage",
    )
    db.add(second_qr)
    await db.flush()
    second_media = MediaAsset(
        tenant_id=tenant.id,
        quote_request_id=second_qr.id,
        file_url="https://cdn.example.com/qr-photo-2.jpg",
        file_key="quote-requests/qr-photo-2.jpg",
        mime_type="image/jpeg",
        size_bytes=1024,
    )
    db.add(second_media)
    await db.commit()

    deleted_keys: list[str] = []

    def fake_s3_client() -> object:
        class Client:
            def delete_object(self, **kwargs: Any) -> None:
                deleted_keys.append(kwargs["Key"])

        return Client()

    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )
    monkeypatch.setattr("app.routers.files.s3_client", fake_s3_client)
    auth = {"Authorization": f"Bearer {token}"}

    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "password": "customer-password-123",
            "acknowledgements": ["financial_record_retention"],
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["media_assets_deleted"] == 1
    assert body["media_objects_failed"] == 0
    assert "quote-requests/qr-photo-2.jpg" in deleted_keys
    assert "quote-requests/qr-photo.jpg" not in deleted_keys

    assert await db.get(MediaAsset, second_media.id) is None
    assert await db.get(MediaAsset, ids["qr_media"]) is not None
    assert await db.get(MediaAsset, ids["quote_media"]) is not None
    assert await db.get(MediaAsset, ids["job_media"]) is not None


async def test_customer_deletion_rolls_back_when_media_object_storage_fails(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, token = await _register_customer(
        client, db, slug=f"customer-delete-media-fail-{uuid4().hex[:8]}"
    )
    ids = await _seed_customer_pii(db, tenant, customer, with_accepted_quote=False)

    def fake_s3_client() -> object:
        class Client:
            def delete_object(self, **kwargs: Any) -> None:
                raise RuntimeError("MinIO unavailable")

        return Client()

    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )
    monkeypatch.setattr("app.routers.files.s3_client", fake_s3_client)
    auth = {"Authorization": f"Bearer {token}"}

    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "password": "customer-password-123",
            "acknowledgements": ["financial_record_retention"],
        },
    )

    assert response.status_code == 503, response.text
    assert response.json()["detail"]["code"] == "media_deletion_retryable"

    # The whole transaction rolled back: account stays active and the media row
    # remains as a retry reference.
    await db.refresh(customer)
    assert customer.is_active is True
    assert customer.email != f"deleted-{customer.id}@deleted.invalid"
    assert await db.get(MediaAsset, ids["qr_media"]) is not None
    qr = await db.get(QuoteRequest, ids["quote_request"])
    assert qr is not None
    assert qr.raw_text == "Replace the consumer unit in the kitchen"


async def test_customer_deletion_does_not_touch_other_tenants(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_a, customer_a, token_a = await _register_customer(
        client, db, slug=f"tenant-a-{uuid4().hex[:8]}"
    )
    ids_a = await _seed_customer_pii(db, tenant_a, customer_a, with_accepted_quote=False)

    tenant_b, customer_b, _token_b = await _register_customer(
        client, db, slug=f"tenant-b-{uuid4().hex[:8]}"
    )
    ids_b = await _seed_customer_pii(db, tenant_b, customer_b, with_accepted_quote=False)

    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )
    monkeypatch.setattr("app.routers.files.s3_client", _noop_s3_client)
    auth = {"Authorization": f"Bearer {token_a}"}

    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer_a.email,
            "password": "customer-password-123",
            "acknowledgements": ["financial_record_retention"],
        },
    )

    assert response.status_code == 200, response.text

    # Tenant A's data is gone/anonymised.
    qr_a = await db.get(QuoteRequest, ids_a["quote_request"])
    assert qr_a is not None and qr_a.raw_text is None
    assert await db.get(MediaAsset, ids_a["qr_media"]) is None

    # Tenant B's identical data is untouched.
    qr_b = await db.get(QuoteRequest, ids_b["quote_request"])
    assert qr_b is not None
    assert qr_b.raw_text == "Replace the consumer unit in the kitchen"
    assert await db.get(MediaAsset, ids_b["qr_media"]) is not None
    comm_b = await db.get(Communication, ids_b["communication"])
    assert comm_b is not None
    assert comm_b.body == "The consumer unit is under the stairs"
    notif_b = await db.get(Notification, ids_b["notification"])
    assert notif_b is not None


async def test_customer_deletion_writes_pii_free_audit_log(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, token = await _register_customer(
        client, db, slug=f"customer-delete-audit-{uuid4().hex[:8]}"
    )
    await _seed_customer_pii(db, tenant, customer, with_accepted_quote=False)
    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )
    monkeypatch.setattr("app.routers.files.s3_client", _noop_s3_client)
    auth = {"Authorization": f"Bearer {token}"}

    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "password": "customer-password-123",
            "acknowledgements": ["financial_record_retention"],
        },
    )

    assert response.status_code == 200, response.text
    entry = await db.scalar(
        select(AuditLog)
        .where(
            AuditLog.tenant_id == tenant.id,
            AuditLog.action == "customer.deleted",
            AuditLog.entity_type == "customer",
            AuditLog.entity_id == customer.id,
        )
        .order_by(AuditLog.created_at.desc())
    )
    assert entry is not None
    assert entry.actor_id is None
    payload = entry.payload
    assert payload["quote_requests_anonymised"] == 1
    assert payload["communications_anonymised"] == 1
    assert payload["notifications_deleted"] == 1
    assert payload["media_assets_deleted"] == 1
    assert "email" not in payload
    assert "name" not in payload


async def test_customer_deletion_succeeds_for_customer_without_contact(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant = Tenant(slug=f"customer-delete-no-contact-{uuid4().hex[:8]}", name="No Contact Co")
    db.add(tenant)
    await db.flush()
    await set_tenant_in_session(db, tenant.id)
    customer = Customer(
        tenant_id=tenant.id,
        email="no-contact@example.com",
        full_name="No Contact Customer",
        password_hash=get_password_hash("customer-password-123"),
        is_active=True,
    )
    db.add(customer)
    await db.commit()
    token = create_access_token(
        customer.id,
        tenant.id,
        role="customer",
        email=customer.email,
        subject_type="customer",
    )
    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )
    auth = {"Authorization": f"Bearer {token}"}

    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "password": "customer-password-123",
            "acknowledgements": ["financial_record_retention"],
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["quote_requests_anonymised"] == 0
    assert body["communications_anonymised"] == 0
    assert body["notifications_deleted"] == 0
    assert body["media_assets_deleted"] == 0
    await db.refresh(customer)
    assert customer.is_active is False
    assert customer.email == f"deleted-{customer.id}@deleted.invalid"


async def test_customer_deletion_removes_media_without_file_key(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, token = await _register_customer(
        client, db, slug=f"customer-delete-no-key-{uuid4().hex[:8]}"
    )
    ids = await _seed_customer_pii(db, tenant, customer, with_accepted_quote=False)

    no_key_media = MediaAsset(
        tenant_id=tenant.id,
        quote_request_id=ids["quote_request"],
        file_url="https://cdn.example.com/no-key.jpg",
        file_key=None,
        mime_type="image/jpeg",
        size_bytes=512,
    )
    db.add(no_key_media)
    await db.commit()

    deleted_keys: list[str] = []

    def fake_s3_client() -> object:
        class Client:
            def delete_object(self, **kwargs: Any) -> None:
                deleted_keys.append(kwargs["Key"])

        return Client()

    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )
    monkeypatch.setattr("app.routers.files.s3_client", fake_s3_client)
    auth = {"Authorization": f"Bearer {token}"}

    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "password": "customer-password-123",
            "acknowledgements": ["financial_record_retention"],
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["media_assets_deleted"] == 2
    assert body["media_objects_failed"] == 0
    assert deleted_keys == ["quote-requests/qr-photo.jpg"]
    assert await db.get(MediaAsset, ids["qr_media"]) is None
    assert await db.get(MediaAsset, no_key_media.id) is None


async def test_customer_deletion_rolls_back_when_s3_client_cannot_be_created(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, token = await _register_customer(
        client, db, slug=f"customer-delete-s3-client-fail-{uuid4().hex[:8]}"
    )
    ids = await _seed_customer_pii(db, tenant, customer, with_accepted_quote=False)

    def broken_s3_client() -> object:
        raise RuntimeError("S3 client unavailable")

    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )
    monkeypatch.setattr("app.routers.files.s3_client", broken_s3_client)
    auth = {"Authorization": f"Bearer {token}"}

    response = await client.post(
        "/customer/me/delete",
        headers=auth,
        json={
            "confirm_email": customer.email,
            "password": "customer-password-123",
            "acknowledgements": ["financial_record_retention"],
        },
    )

    assert response.status_code == 503, response.text
    assert response.json()["detail"]["code"] == "media_deletion_retryable"
    await db.refresh(customer)
    assert customer.is_active is True
    assert await db.get(MediaAsset, ids["qr_media"]) is not None


async def test_anonymise_customer_data_directly_covers_retention_branches(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-anon-direct-{uuid4().hex[:8]}"
    )
    ids = await _seed_customer_pii(db, tenant, customer)

    second_qr = QuoteRequest(
        tenant_id=tenant.id,
        customer_id=customer.id,
        contact_id=ids["contact"],
        property_id=ids["property"],
        source="web_form",
        raw_text="Non-financial request",
    )
    db.add(second_qr)
    await db.flush()
    second_media = MediaAsset(
        tenant_id=tenant.id,
        quote_request_id=second_qr.id,
        file_url="https://cdn.example.com/non-financial.jpg",
        file_key="quote-requests/non-financial.jpg",
        mime_type="image/jpeg",
        size_bytes=1024,
    )
    db.add(second_media)
    await db.commit()

    deleted_keys: list[str] = []

    def fake_s3_client() -> object:
        class Client:
            def delete_object(self, **kwargs: Any) -> None:
                deleted_keys.append(kwargs["Key"])

        return Client()

    monkeypatch.setattr("app.routers.files.s3_client", fake_s3_client)

    counts = await _anonymise_customer_data(db, customer=customer, deleted_at=datetime.utcnow())

    assert counts["quote_requests_anonymised"] == 2
    assert counts["communications_anonymised"] == 1
    assert counts["notifications_deleted"] == 1
    assert counts["media_assets_deleted"] == 1
    assert counts["media_objects_failed"] == 0
    assert deleted_keys == ["quote-requests/non-financial.jpg"]

    qr = await db.get(QuoteRequest, ids["quote_request"])
    assert qr is not None
    assert qr.raw_text is None
    second = await db.get(QuoteRequest, second_qr.id)
    assert second is not None
    assert second.raw_text is None

    assert await db.get(MediaAsset, second_media.id) is None
    assert await db.get(MediaAsset, ids["qr_media"]) is not None
    assert await db.get(MediaAsset, ids["quote_media"]) is not None
    assert await db.get(MediaAsset, ids["job_media"]) is not None


async def test_anonymise_customer_data_directly_raises_on_storage_failure(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-anon-fail-{uuid4().hex[:8]}"
    )
    ids = await _seed_customer_pii(db, tenant, customer, with_accepted_quote=False)

    def fake_s3_client() -> object:
        class Client:
            def delete_object(self, **kwargs: Any) -> None:
                raise RuntimeError("MinIO unavailable")

        return Client()

    monkeypatch.setattr("app.routers.files.s3_client", fake_s3_client)

    with pytest.raises(CustomerDeletionMediaError):
        await _anonymise_customer_data(db, customer=customer, deleted_at=datetime.utcnow())

    assert await db.get(MediaAsset, ids["qr_media"]) is not None


async def test_delete_current_customer_directly_succeeds(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-delete-direct-{uuid4().hex[:8]}"
    )
    await _seed_customer_pii(db, tenant, customer, with_accepted_quote=False)
    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )
    monkeypatch.setattr("app.routers.files.s3_client", _noop_s3_client)

    data = CustomerDeletionRequest(
        confirm_email=customer.email,
        password="customer-password-123",
        acknowledgements=["financial_record_retention"],
    )
    result = await delete_current_customer(data, customer, db)

    assert result.status == "deleted"
    assert result.quote_requests_anonymised == 1
    assert result.communications_anonymised == 1
    assert result.notifications_deleted == 1
    assert result.media_assets_deleted == 1
    assert result.media_objects_failed == 0
    await db.refresh(customer)
    assert customer.is_active is False


async def test_delete_current_customer_directly_returns_retryable_media_error(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-delete-direct-fail-{uuid4().hex[:8]}"
    )
    await _seed_customer_pii(db, tenant, customer, with_accepted_quote=False)
    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )

    def fake_s3_client() -> object:
        class Client:
            def delete_object(self, **kwargs: Any) -> None:
                raise RuntimeError("MinIO unavailable")

        return Client()

    monkeypatch.setattr("app.routers.files.s3_client", fake_s3_client)

    data = CustomerDeletionRequest(
        confirm_email=customer.email,
        password="customer-password-123",
        acknowledgements=["financial_record_retention"],
    )
    with pytest.raises(HTTPException) as exc_info:
        await delete_current_customer(data, customer, db)

    assert exc_info.value.status_code == 503
    detail = exc_info.value.detail
    assert isinstance(detail, dict)
    assert detail["code"] == "media_deletion_retryable"
    await db.refresh(customer)
    assert customer.is_active is True


async def test_link_quote_requests_by_contact_directly_covers_branches(
    client: AsyncClient, db: AsyncSession
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-link-{uuid4().hex[:8]}"
    )
    customer.email = "linkme@example.com"
    customer.phone = "07700 900111"
    await db.commit()

    # No email/phone -> returns 0 immediately.
    no_info = Customer(
        tenant_id=tenant.id,
        email=None,
        phone=None,
        full_name="No Info",
        password_hash=get_password_hash("x"),
        is_active=True,
    )
    assert await _link_quote_requests_by_contact(db, no_info) == 0

    # Matching contact email claims the unowned request.
    await set_tenant_in_session(db, tenant.id)
    contact = Contact(
        tenant_id=tenant.id,
        name="Lead",
        email="linkme@example.com",
        phone="07700 900111",
    )
    db.add(contact)
    await db.flush()
    lead = QuoteRequest(
        tenant_id=tenant.id,
        contact_id=contact.id,
        source="web_form",
        raw_text="Fuse board",
    )
    db.add(lead)
    await db.commit()

    linked = await _link_quote_requests_by_contact(db, customer)
    assert linked == 1
    await db.refresh(lead)
    assert lead.customer_id == customer.id


async def test_resolve_active_tenant_directly_returns_or_raises(
    client: AsyncClient, db: AsyncSession
) -> None:
    slug = f"resolve-{uuid4().hex[:8]}"
    tenant = Tenant(slug=slug, name="Resolve Co")
    db.add(tenant)
    await db.commit()

    resolved = await _resolve_active_tenant(db, slug)
    assert resolved.id == tenant.id

    tenant.is_active = False
    await db.commit()
    with pytest.raises(HTTPException) as exc_info:
        await _resolve_active_tenant(db, slug)
    assert exc_info.value.status_code == 404


async def test_get_customer_quote_and_invoice_helpers_return_or_404(
    client: AsyncClient, db: AsyncSession
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-helpers-{uuid4().hex[:8]}"
    )
    ids = await _seed_customer_pii(db, tenant, customer, with_accepted_quote=True)

    # Existing quote is found.
    quote = await _get_customer_quote(db, customer, ids["quote"])
    assert quote.id == ids["quote"]

    # Missing/foreign quote raises 404.
    with pytest.raises(HTTPException) as exc_info:
        await _get_customer_quote(db, customer, uuid4())
    assert exc_info.value.status_code == 404

    # Invoice helper also 404s when missing.
    with pytest.raises(HTTPException) as exc_info:
        await _get_customer_invoice(db, customer, uuid4())
    assert exc_info.value.status_code == 404


async def test_customer_invoice_helpers_directly_cover_branding_and_404(
    client: AsyncClient, db: AsyncSession
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-invoice-helper-{uuid4().hex[:8]}"
    )
    await set_tenant_in_session(db, tenant.id)
    contact = await db.scalar(
        select(Contact).where(Contact.tenant_id == tenant.id, Contact.email == customer.email)
    )
    assert contact is not None
    invoice = Invoice(
        tenant_id=tenant.id,
        contact_id=contact.id,
        invoice_number=f"INV-{uuid4().hex[:8]}",
        status="sent",
        issue_date=datetime.utcnow(),
        due_date=datetime.utcnow() + timedelta(days=14),
        subtotal=Decimal("100.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
    )
    db.add(invoice)
    await db.commit()

    found = await _get_customer_invoice(db, customer, invoice.id)
    assert found.id == invoice.id

    read = _customer_invoice_read(found, tenant)
    assert read.business_name == tenant.name
    assert read.total == Decimal("120.00")

    # Tenant-less fallback branding.
    read_none = _customer_invoice_read(found, None)
    assert read_none.business_name == "Your electrician"


async def test_accept_quote_directly_accepts_sent_and_rejects_non_sent(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-accept-{uuid4().hex[:8]}"
    )
    await set_tenant_in_session(db, tenant.id)

    approved_quote = Quote(
        tenant_id=tenant.id,
        contact_id=customer.contact_id,
        title="Approved quote",
        status="approved",
        subtotal=Decimal("100.00"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
    )
    db.add(approved_quote)
    await db.flush()

    with pytest.raises(HTTPException) as exc_info:
        await accept_quote(approved_quote.id, customer, db)
    assert exc_info.value.status_code == 400
    assert "cannot be accepted" in str(exc_info.value.detail)

    sent_quote = Quote(
        tenant_id=tenant.id,
        contact_id=customer.contact_id,
        title="Sent quote",
        status="sent",
        subtotal=Decimal("100.00"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
    )
    db.add(sent_quote)
    await db.commit()

    monkeypatch.setattr("app.quote_acceptance.send_customer_email", AsyncMock(return_value=True))
    result = await accept_quote(
        sent_quote.id,
        customer,
        db,
        CustomerQuoteAccept(preferred_dates=["2026-12-26"]),
    )
    assert result.status == "approved"


async def test_reject_quote_directly_rejects_sent_and_blocks_non_sent(
    client: AsyncClient,
    db: AsyncSession,
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-reject-{uuid4().hex[:8]}"
    )
    await set_tenant_in_session(db, tenant.id)

    approved_quote = Quote(
        tenant_id=tenant.id,
        contact_id=customer.contact_id,
        title="Approved quote",
        status="approved",
        subtotal=Decimal("100.00"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
    )
    db.add(approved_quote)
    await db.flush()

    with pytest.raises(HTTPException) as exc_info:
        await reject_quote(approved_quote.id, customer, db)
    assert exc_info.value.status_code == 400
    assert "cannot be rejected" in str(exc_info.value.detail)

    sent_quote = Quote(
        tenant_id=tenant.id,
        contact_id=customer.contact_id,
        title="Sent quote",
        status="sent",
        subtotal=Decimal("100.00"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
    )
    db.add(sent_quote)
    await db.commit()

    result = await reject_quote(sent_quote.id, customer, db)
    assert result.status == "rejected"


async def test_customer_appointment_routes_directly(
    client: AsyncClient,
    db: AsyncSession,
) -> None:
    _tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-appointment-{uuid4().hex[:8]}"
    )
    start = datetime(2026, 12, 26, 9, 0)
    end = datetime(2026, 12, 26, 11, 0)

    # contact_id in the payload is ignored; pass a different UUID to prove it.
    created = await create_customer_appointment(
        AppointmentCreate(
            title="Site visit",
            start_at=start,
            end_at=end,
            contact_id=uuid4(),
        ),
        customer,
        db,
    )
    assert created.title == "Site visit"
    assert created.contact_id == customer.contact_id

    listing = await list_my_appointments(customer, db)
    assert len(listing) == 1
    assert listing[0].id == created.id


async def test_customer_invoice_routes_directly(
    client: AsyncClient,
    db: AsyncSession,
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-invoice-{uuid4().hex[:8]}"
    )
    await set_tenant_in_session(db, tenant.id)
    invoice = Invoice(
        tenant_id=tenant.id,
        contact_id=customer.contact_id,
        invoice_number=f"INV-{uuid4().hex[:8]}",
        status="sent",
        issue_date=datetime.utcnow(),
        due_date=datetime.utcnow() + timedelta(days=14),
        subtotal=Decimal("100.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
    )
    db.add(invoice)
    await db.commit()

    rows = await list_my_invoices(customer, db)
    assert len(rows) == 1
    assert rows[0].invoice_number == invoice.invoice_number

    detail = await get_my_invoice(invoice.id, customer, db)
    assert detail.total == Decimal("120.00")
    assert detail.payment_url is None


async def test_pay_my_invoice_directly_blocks_paid_and_unconfigured_payments(
    client: AsyncClient,
    db: AsyncSession,
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-pay-{uuid4().hex[:8]}"
    )
    await set_tenant_in_session(db, tenant.id)

    paid_invoice = Invoice(
        tenant_id=tenant.id,
        contact_id=customer.contact_id,
        invoice_number=f"INV-{uuid4().hex[:8]}",
        status="paid",
        issue_date=datetime.utcnow(),
        due_date=datetime.utcnow() + timedelta(days=14),
        subtotal=Decimal("100.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
        paid_at=datetime.utcnow(),
    )
    db.add(paid_invoice)
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await pay_my_invoice(paid_invoice.id, customer, db)
    assert exc_info.value.status_code == 400
    assert "already paid" in str(exc_info.value.detail)

    sent_invoice = Invoice(
        tenant_id=tenant.id,
        contact_id=customer.contact_id,
        invoice_number=f"INV-{uuid4().hex[:8]}",
        status="sent",
        issue_date=datetime.utcnow(),
        due_date=datetime.utcnow() + timedelta(days=14),
        subtotal=Decimal("100.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
    )
    db.add(sent_invoice)
    await db.commit()

    with pytest.raises(HTTPException) as exc_info:
        await pay_my_invoice(sent_invoice.id, customer, db)
    assert exc_info.value.status_code == 409
    assert "bank transfer" in str(exc_info.value.detail)


async def test_portal_invoice_payment_url_directly_returns_none_when_unavailable(
    client: AsyncClient,
    db: AsyncSession,
) -> None:
    tenant, customer, _token = await _register_customer(
        client, db, slug=f"customer-payment-url-{uuid4().hex[:8]}"
    )
    await set_tenant_in_session(db, tenant.id)
    invoice = Invoice(
        tenant_id=tenant.id,
        contact_id=customer.contact_id,
        invoice_number=f"INV-{uuid4().hex[:8]}",
        status="sent",
        issue_date=datetime.utcnow(),
        due_date=datetime.utcnow() + timedelta(days=14),
        subtotal=Decimal("100.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
    )
    db.add(invoice)
    await db.commit()

    assert await _portal_invoice_payment_url(db, invoice, None) is None

    invoice.status = "paid"
    await db.commit()
    assert await _portal_invoice_payment_url(db, invoice, tenant) is None

    invoice.status = "sent"
    await db.commit()
    # Stripe is not configured in the test environment.
    assert await _portal_invoice_payment_url(db, invoice, tenant) is None


@pytest.fixture()
def _enable_rate_limiter() -> Iterator[None]:
    """Re-enable the limiter for these tests and clear its in-memory buckets."""
    previous = limiter.enabled
    limiter.enabled = True
    limiter.reset()
    try:
        yield
    finally:
        limiter.reset()
        limiter.enabled = previous


async def test_request_deletion_verification_rate_limit(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    _enable_rate_limiter: None,
) -> None:
    _, _customer, _, auth = await _passwordless_customer_setup(client, db)
    monkeypatch.setattr(
        "app.routers.customer_portal.send_event_email", AsyncMock(return_value=True)
    )

    for _ in range(3):
        response = await client.post("/customer/me/request-deletion-verification", headers=auth)
        assert response.status_code == 200

    limited = await client.post("/customer/me/request-deletion-verification", headers=auth)
    assert limited.status_code == 429
