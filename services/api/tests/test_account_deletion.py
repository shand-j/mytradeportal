"""In-app admin account deletion and retention tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from app.models import (
    Contact,
    Customer,
    CustomerPortalToken,
    Invoice,
    PasswordResetToken,
    StripeAccount,
    Subscription,
    SubscriptionEntitlement,
    Tenant,
    User,
)
from app.rls import set_tenant_in_session
from app.security import create_access_token, get_password_hash
from httpx import AsyncClient
from sqlalchemy import select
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
    tenant = Tenant(slug=f"delete-engineer-{uuid4().hex[:8]}", name="Engineer Co")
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


async def test_passwordless_customer_deletion_requires_fresh_mailbox_verification(
    client: AsyncClient, db: AsyncSession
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

    response = await client.post(
        "/customer/me/delete",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "confirm_email": customer.email,
            "acknowledgements": ["financial_record_retention"],
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "fresh_mailbox_verification_required"
    await db.refresh(customer)
    assert customer.is_active is True
    assert customer.email == "passwordless@example.com"
    await db.refresh(portal_token)
    assert portal_token.revoked_at is None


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


async def test_customer_deletion_requires_auth(client: AsyncClient) -> None:
    response = await client.post(
        "/customer/me/delete",
        json={
            "confirm_email": "customer@example.com",
            "acknowledgements": ["financial_record_retention"],
        },
    )
    assert response.status_code == 401
