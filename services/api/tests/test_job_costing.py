"""Financial integrity tests for wholesaler costs and live job margins."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, cast

import pytest
from app.job_costing import calculate_job_margins, summarise_margins
from app.models import (
    Contact,
    Invoice,
    Job,
    Quote,
    SupplierInvoice,
    SupplierInvoiceLine,
    Tenant,
    User,
)
from app.rls import bypass_rls_for_transaction, set_tenant_in_session
from sqlalchemy import func, select


@pytest.fixture
async def tenant(admin_client: Any, db: Any) -> Tenant:
    user = await db.scalar(select(User).where(User.email == "admin@test.local"))
    assert user is not None
    tenant_row = await db.get(Tenant, user.tenant_id)
    assert tenant_row is not None
    return cast("Tenant", tenant_row)


@pytest.fixture
async def job(db: Any, tenant: Tenant) -> Job:
    contact = Contact(tenant_id=tenant.id, name="Margin Customer", email="margin@example.com")
    db.add(contact)
    await db.flush()
    quote = Quote(
        tenant_id=tenant.id,
        contact_id=contact.id,
        title="Consumer unit",
        status="approved",
        subtotal=Decimal("500.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("100.00"),
        total=Decimal("605.00"),
        rounding_adjustment=Decimal("5.00"),
    )
    db.add(quote)
    await db.flush()
    row = Job(
        tenant_id=tenant.id,
        contact_id=contact.id,
        quote_id=quote.id,
        title="Replace consumer unit",
        status="in_progress",
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


def bill_payload() -> dict[str, Any]:
    return {
        "supplier_name": "CEF",
        "invoice_number": "CEF-1001",
        "issue_date": date.today().isoformat(),
        "vat_rate": "0.20",
        "lines": [
            {
                "description": "Consumer unit",
                "category": "materials",
                "quantity": "1",
                "unit_cost": "100.00",
            },
            {
                "description": "Fitting labour bought in",
                "category": "labour",
                "quantity": "1",
                "unit_cost": "50.00",
            },
        ],
    }


async def test_supplier_invoice_retry_and_live_quoted_margin(
    admin_client: Any, db: Any, tenant: Tenant, job: Job
) -> None:
    first = await admin_client.post(f"/jobs/{job.id}/supplier-invoices", json=bill_payload())
    second = await admin_client.post(f"/jobs/{job.id}/supplier-invoices", json=bill_payload())

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["subtotal"] == "150.00"
    assert first.json()["vat_amount"] == "30.00"
    assert first.json()["total"] == "180.00"
    count = await db.scalar(
        select(func.count(SupplierInvoice.id)).where(SupplierInvoice.job_id == job.id)
    )
    assert count == 1

    response = await admin_client.get(f"/jobs/{job.id}/margin")
    assert response.status_code == 200
    margin = response.json()
    assert margin["quoted_revenue"] == "505.00"
    assert margin["margin_revenue"] == "505.00"
    assert margin["revenue_basis"] == "quoted"
    assert margin["supplier_cost"] == "150.00"
    assert margin["margin_amount"] == "355.00"
    assert margin["margin_percent"] == "70.30"
    assert margin["cost_by_category"] == {"labour": "50.00", "materials": "100.00"}
    direct = await calculate_job_margins(db, tenant.id, [job])
    assert direct[0].margin_amount == Decimal("355.00")
    assert direct[0].cost_by_category["materials"] == Decimal("100.00")


async def test_invoiced_margin_and_voided_cost(
    admin_client: Any, db: Any, tenant: Tenant, job: Job
) -> None:
    invoice = Invoice(
        tenant_id=tenant.id,
        contact_id=job.contact_id,
        job_id=job.id,
        quote_id=job.quote_id,
        invoice_number="INV-MARGIN-1",
        status="sent",
        subtotal=Decimal("400.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("80.00"),
        total=Decimal("480.00"),
    )
    db.add(invoice)
    active = SupplierInvoice(
        tenant_id=tenant.id,
        job_id=job.id,
        supplier_name="Screwfix",
        invoice_number="SF-1",
        issue_date=date.today(),
        status="authorised",
        subtotal=Decimal("100.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("20.00"),
        total=Decimal("120.00"),
    )
    voided = SupplierInvoice(
        tenant_id=tenant.id,
        job_id=job.id,
        supplier_name="Screwfix",
        invoice_number="SF-2",
        issue_date=date.today(),
        status="voided",
        subtotal=Decimal("900.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("180.00"),
        total=Decimal("1080.00"),
    )
    db.add_all([active, voided])
    await db.commit()

    response = await admin_client.get(f"/jobs/{job.id}/margin")
    assert response.json()["revenue_basis"] == "invoiced"
    assert response.json()["invoiced_revenue"] == "400.00"
    assert response.json()["supplier_cost"] == "100.00"
    assert response.json()["margin_amount"] == "300.00"
    assert response.json()["margin_percent"] == "75.00"
    assert response.json()["projected_margin"] == "405.00"


async def test_zero_revenue_has_null_percentage_and_csv(
    admin_client: Any, db: Any, tenant: Tenant
) -> None:
    contact = Contact(tenant_id=tenant.id, name="Zero Revenue")
    db.add(contact)
    await db.flush()
    zero_job = Job(
        tenant_id=tenant.id, contact_id=contact.id, title="Unquoted survey", status="draft"
    )
    db.add(zero_job)
    await db.commit()

    report = await admin_client.get("/accounting/margins", params={"job_status": "draft"})
    assert report.status_code == 200
    assert report.json()["jobs"][0]["margin_percent"] is None

    csv_response = await admin_client.get("/accounting/margins.csv", params={"job_status": "draft"})
    assert csv_response.status_code == 200
    assert "Unquoted survey" in csv_response.text
    assert "Margin percent" in csv_response.text

    invalid = await admin_client.get(
        "/accounting/margins",
        params={"date_from": "2027-01-02", "date_to": "2027-01-01"},
    )
    assert invalid.status_code == 400


async def test_supplier_bill_allocation_is_tenant_scoped(
    admin_client: Any, db: Any, tenant: Tenant, job: Job
) -> None:
    await bypass_rls_for_transaction(db)
    other_tenant = Tenant(slug="other-cost-tenant", name="Other Cost Tenant", status="active")
    db.add(other_tenant)
    await db.flush()
    other_contact = Contact(tenant_id=other_tenant.id, name="Other Customer")
    db.add(other_contact)
    await db.flush()
    other_job = Job(tenant_id=other_tenant.id, contact_id=other_contact.id, title="Other Job")
    db.add(other_job)
    await db.commit()
    await set_tenant_in_session(db, tenant.id)

    bill = SupplierInvoice(
        tenant_id=tenant.id,
        supplier_name="CEF",
        invoice_number="UNALLOCATED-1",
        issue_date=date.today(),
        status="authorised",
        subtotal=Decimal("25.00"),
        vat_rate=Decimal("0.20"),
        vat_amount=Decimal("5.00"),
        total=Decimal("30.00"),
        lines=[
            SupplierInvoiceLine(
                tenant_id=tenant.id,
                description="Cable",
                category="materials",
                quantity=Decimal("1"),
                unit_cost=Decimal("25"),
                total=Decimal("25"),
            )
        ],
    )
    db.add(bill)
    await db.commit()

    listed = await admin_client.get("/accounting/supplier-invoices", params={"unallocated": True})
    assert listed.status_code == 200
    assert [row["invoice_number"] for row in listed.json()] == ["UNALLOCATED-1"]
    invalid = await admin_client.patch(
        f"/accounting/supplier-invoices/{bill.id}", json={"job_id": str(other_job.id)}
    )
    assert invalid.status_code == 404
    assigned = await admin_client.patch(
        f"/accounting/supplier-invoices/{bill.id}", json={"job_id": str(job.id)}
    )
    assert assigned.status_code == 200
    assert assigned.json()["job_id"] == str(job.id)


async def test_empty_margin_report_is_zeroed(db: Any, tenant: Tenant) -> None:
    assert await calculate_job_margins(db, tenant.id, []) == []
    summary = summarise_margins([])
    assert summary.total_invoiced_revenue == Decimal("0.00")
    assert summary.total_supplier_cost == Decimal("0.00")
    assert summary.total_margin == Decimal("0.00")
    assert summary.margin_percent is None
