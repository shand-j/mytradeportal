"""Wholesaler invoice capture and live job-margin reporting."""

from __future__ import annotations

import csv
from datetime import date, datetime
from decimal import Decimal
from io import StringIO
from typing import Annotated
from uuid import UUID  # noqa: TC003

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies import ActiveUserDep, TenantDep  # noqa: TC001
from app.job_costing import calculate_job_margins, money, summarise_margins
from app.models import Job, SupplierInvoice, SupplierInvoiceLine
from app.rls import set_tenant_in_session
from app.schemas import (
    JobMarginRead,
    JobMarginReportRead,
    SupplierInvoiceCreate,
    SupplierInvoiceRead,
    SupplierInvoiceUpdate,
)

router = APIRouter(tags=["Job costing"])
DbDep = Annotated[AsyncSession, Depends(get_db)]


async def _job(db: AsyncSession, tenant_id: UUID, job_id: UUID) -> Job:
    job = await db.get(Job, job_id)
    if job is None or job.tenant_id != tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


async def _bill(db: AsyncSession, tenant_id: UUID, bill_id: UUID) -> SupplierInvoice:
    result = await db.execute(
        select(SupplierInvoice)
        .options(selectinload(SupplierInvoice.lines))
        .where(SupplierInvoice.id == bill_id, SupplierInvoice.tenant_id == tenant_id)
    )
    bill = result.scalar_one_or_none()
    if bill is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Supplier invoice not found"
        )
    return bill


async def _bills(
    db: AsyncSession, tenant_id: UUID, job_id: UUID | None = None
) -> list[SupplierInvoice]:
    query = (
        select(SupplierInvoice)
        .options(selectinload(SupplierInvoice.lines))
        .where(SupplierInvoice.tenant_id == tenant_id)
        .order_by(SupplierInvoice.issue_date.desc(), SupplierInvoice.created_at.desc())
    )
    if job_id is not None:
        query = query.where(SupplierInvoice.job_id == job_id)
    result = await db.execute(query)
    return list(result.scalars().all())


@router.get("/jobs/{job_id}/supplier-invoices")
async def list_job_supplier_invoices(
    job_id: UUID,
    tenant: TenantDep,
    db: DbDep,
) -> list[SupplierInvoiceRead]:
    await set_tenant_in_session(db, tenant.id)
    await _job(db, tenant.id, job_id)
    bills = await _bills(db, tenant.id, job_id)
    return [SupplierInvoiceRead.model_validate(bill) for bill in bills]


@router.post("/jobs/{job_id}/supplier-invoices", status_code=status.HTTP_201_CREATED)
async def create_supplier_invoice(
    job_id: UUID,
    data: SupplierInvoiceCreate,
    response: Response,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> SupplierInvoiceRead:
    """Create or return the same natural-key bill after a client retry."""
    await set_tenant_in_session(db, tenant.id)
    await _job(db, tenant.id, job_id)
    existing = await db.scalar(
        select(SupplierInvoice).where(
            SupplierInvoice.tenant_id == tenant.id,
            SupplierInvoice.job_id == job_id,
            SupplierInvoice.supplier_name == data.supplier_name,
            SupplierInvoice.invoice_number == data.invoice_number,
        )
    )
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return SupplierInvoiceRead.model_validate(await _bill(db, tenant.id, existing.id))

    subtotal = money(sum((line.quantity * line.unit_cost for line in data.lines), Decimal("0")))
    vat_amount = money(subtotal * data.vat_rate)
    bill = SupplierInvoice(
        tenant_id=tenant.id,
        job_id=job_id,
        supplier_name=data.supplier_name,
        invoice_number=data.invoice_number,
        issue_date=data.issue_date,
        due_date=data.due_date,
        status=data.status,
        currency_code=data.currency_code,
        subtotal=subtotal,
        vat_rate=data.vat_rate,
        vat_amount=vat_amount,
        total=money(subtotal + vat_amount),
        source="manual",
        notes=data.notes,
        lines=[
            SupplierInvoiceLine(
                tenant_id=tenant.id,
                description=line.description,
                category=line.category,
                quantity=line.quantity,
                unit_cost=line.unit_cost,
                total=money(line.quantity * line.unit_cost),
            )
            for line in data.lines
        ],
    )
    db.add(bill)
    await db.flush()
    return SupplierInvoiceRead.model_validate(await _bill(db, tenant.id, bill.id))


@router.get("/jobs/{job_id}/margin")
async def get_job_margin(job_id: UUID, tenant: TenantDep, db: DbDep) -> JobMarginRead:
    await set_tenant_in_session(db, tenant.id)
    job = await _job(db, tenant.id, job_id)
    return (await calculate_job_margins(db, tenant.id, [job]))[0]


@router.get("/accounting/supplier-invoices")
async def list_supplier_invoices(
    tenant: TenantDep,
    db: DbDep,
    unallocated: bool = False,
) -> list[SupplierInvoiceRead]:
    await set_tenant_in_session(db, tenant.id)
    bills = await _bills(db, tenant.id)
    if unallocated:
        bills = [bill for bill in bills if bill.job_id is None]
    return [SupplierInvoiceRead.model_validate(bill) for bill in bills]


@router.patch("/accounting/supplier-invoices/{bill_id}")
async def update_supplier_invoice(
    bill_id: UUID,
    data: SupplierInvoiceUpdate,
    tenant: TenantDep,
    current_user: ActiveUserDep,
    db: DbDep,
) -> SupplierInvoiceRead:
    await set_tenant_in_session(db, tenant.id)
    bill = await _bill(db, tenant.id, bill_id)
    changes = data.model_dump(exclude_unset=True)
    if "job_id" in changes:
        if data.job_id is not None:
            await _job(db, tenant.id, data.job_id)
        bill.job_id = data.job_id
    if "status" in changes and data.status is not None:
        bill.status = data.status
    if "notes" in changes:
        bill.notes = data.notes
    await db.flush()
    return SupplierInvoiceRead.model_validate(bill)


async def _report_rows(
    db: AsyncSession,
    tenant_id: UUID,
    date_from: date | None,
    date_to: date | None,
    job_status: str | None,
) -> list[JobMarginRead]:
    query = select(Job).where(Job.tenant_id == tenant_id).order_by(Job.created_at.desc())
    if date_from is not None:
        query = query.where(Job.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to is not None:
        query = query.where(Job.created_at < datetime.combine(date_to, datetime.max.time()))
    if job_status is not None:
        query = query.where(Job.status == job_status)
    jobs = list((await db.execute(query)).scalars().all())
    return await calculate_job_margins(db, tenant_id, jobs)


@router.get("/accounting/margins")
async def job_margin_report(
    tenant: TenantDep,
    db: DbDep,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    job_status: str | None = Query(default=None),
) -> JobMarginReportRead:
    await set_tenant_in_session(db, tenant.id)
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(status_code=400, detail="date_from must be on or before date_to")
    return summarise_margins(await _report_rows(db, tenant.id, date_from, date_to, job_status))


@router.get("/accounting/margins.csv")
async def job_margin_csv(
    tenant: TenantDep,
    db: DbDep,
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    job_status: str | None = Query(default=None),
) -> Response:
    await set_tenant_in_session(db, tenant.id)
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(status_code=400, detail="date_from must be on or before date_to")
    rows = await _report_rows(db, tenant.id, date_from, date_to, job_status)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Job",
            "Status",
            "Revenue basis",
            "Quoted revenue ex VAT",
            "Invoiced revenue ex VAT",
            "Supplier cost ex VAT",
            "Margin GBP",
            "Margin percent",
            "Supplier invoices",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row.job_title,
                row.job_status,
                row.revenue_basis,
                row.quoted_revenue,
                row.invoiced_revenue,
                row.supplier_cost,
                row.margin_amount,
                "" if row.margin_percent is None else row.margin_percent,
                row.supplier_invoice_count,
            ]
        )
    return Response(
        content=output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="job-margins.csv"'},
    )
