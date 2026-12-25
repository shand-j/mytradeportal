"""In-app admin account deletion and retention tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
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


async def test_customer_deletion_deletes_eligible_media_and_preserves_financial_media(
    client: AsyncClient,
    db: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, customer, token = await _register_customer(
        client, db, slug=f"customer-delete-media-{uuid4().hex[:8]}"
    )
    ids = await _seed_customer_pii(db, tenant, customer)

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
    assert "quote-requests/qr-photo.jpg" in deleted_keys

    assert await db.get(MediaAsset, ids["qr_media"]) is None
    assert await db.get(MediaAsset, ids["quote_media"]) is not None
    assert await db.get(MediaAsset, ids["job_media"]) is not None


async def test_customer_deletion_media_object_storage_failure_is_fail_open(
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

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["media_assets_deleted"] == 1
    assert body["media_objects_failed"] == 1
    assert await db.get(MediaAsset, ids["qr_media"]) is None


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
