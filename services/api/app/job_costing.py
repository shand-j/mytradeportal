"""Consistent ex-VAT job revenue, wholesaler costs and margin calculations."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import TYPE_CHECKING, Literal

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models import Invoice, Job, Quote, SupplierInvoice
from app.schemas import JobMarginRead, JobMarginReportRead

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

_ZERO = Decimal("0.00")
_ACTIVE_SALES_STATUSES = ("sent", "paid")
_ACTIVE_COST_STATUSES = ("draft", "authorised", "paid")


def money(value: Decimal | int | str | None) -> Decimal:
    return Decimal(str(value or 0)).quantize(_ZERO)


def percentage(margin: Decimal, revenue: Decimal) -> Decimal | None:
    if revenue == 0:
        return None
    return (margin / revenue * Decimal("100")).quantize(_ZERO)


async def calculate_job_margins(
    db: AsyncSession,
    tenant_id: UUID,
    jobs: list[Job],
) -> list[JobMarginRead]:
    """Calculate current and projected margin without mixing VAT into profit."""
    if not jobs:
        return []
    job_ids = [job.id for job in jobs]
    quote_ids = [job.quote_id for job in jobs if job.quote_id is not None]

    quoted: dict[UUID, Decimal] = {}
    if quote_ids:
        quotes = await db.execute(
            select(Quote).where(
                Quote.tenant_id == tenant_id,
                Quote.id.in_(quote_ids),
                Quote.status.in_(["approved", "invoiced"]),
            )
        )
        quoted = {
            quote.id: money(quote.subtotal) + money(quote.rounding_adjustment)
            for quote in quotes.scalars().all()
        }

    invoiced: dict[UUID, Decimal] = defaultdict(lambda: _ZERO)
    issued_invoice_count: dict[UUID, int] = defaultdict(int)
    sales = await db.execute(
        select(Invoice).where(
            Invoice.tenant_id == tenant_id,
            Invoice.job_id.in_(job_ids),
            Invoice.status.in_(_ACTIVE_SALES_STATUSES),
        )
    )
    for invoice in sales.scalars().all():
        if invoice.job_id is None:
            continue
        invoiced[invoice.job_id] += money(invoice.subtotal) + money(invoice.rounding_adjustment)
        issued_invoice_count[invoice.job_id] += 1

    supplier_cost: dict[UUID, Decimal] = defaultdict(lambda: _ZERO)
    supplier_count: dict[UUID, int] = defaultdict(int)
    categories: dict[UUID, dict[str, Decimal]] = defaultdict(dict)
    bills = await db.execute(
        select(SupplierInvoice)
        .options(selectinload(SupplierInvoice.lines))
        .where(
            SupplierInvoice.tenant_id == tenant_id,
            SupplierInvoice.job_id.in_(job_ids),
            SupplierInvoice.status.in_(_ACTIVE_COST_STATUSES),
        )
    )
    for bill in bills.scalars().all():
        if bill.job_id is None:
            continue
        supplier_cost[bill.job_id] += money(bill.subtotal)
        supplier_count[bill.job_id] += 1
        for line in bill.lines:
            previous = categories[bill.job_id].get(line.category, _ZERO)
            categories[bill.job_id][line.category] = money(previous + line.total)

    rows: list[JobMarginRead] = []
    revenue_basis: Literal["invoiced", "quoted", "none"]
    for job in jobs:
        quoted_revenue = quoted.get(job.quote_id, _ZERO) if job.quote_id else _ZERO
        invoiced_revenue = money(invoiced[job.id])
        if issued_invoice_count[job.id]:
            revenue_basis = "invoiced"
            margin_revenue = invoiced_revenue
        elif job.quote_id in quoted:
            revenue_basis = "quoted"
            margin_revenue = quoted_revenue
        else:
            revenue_basis = "none"
            margin_revenue = _ZERO
        cost = money(supplier_cost[job.id])
        margin = money(margin_revenue - cost)
        rows.append(
            JobMarginRead(
                job_id=job.id,
                job_title=job.title,
                job_status=job.status,
                quoted_revenue=quoted_revenue,
                invoiced_revenue=invoiced_revenue,
                margin_revenue=margin_revenue,
                revenue_basis=revenue_basis,
                supplier_cost=cost,
                margin_amount=margin,
                margin_percent=percentage(margin, margin_revenue),
                projected_margin=money(quoted_revenue - cost) if job.quote_id in quoted else None,
                supplier_invoice_count=supplier_count[job.id],
                cost_by_category=categories[job.id],
            )
        )
    return rows


def summarise_margins(rows: list[JobMarginRead]) -> JobMarginReportRead:
    invoiced = money(sum((row.invoiced_revenue for row in rows), _ZERO))
    cost = money(sum((row.supplier_cost for row in rows), _ZERO))
    current_revenue = money(sum((row.margin_revenue for row in rows), _ZERO))
    margin = money(sum((row.margin_amount for row in rows), _ZERO))
    return JobMarginReportRead(
        jobs=rows,
        total_invoiced_revenue=invoiced,
        total_supplier_cost=cost,
        total_margin=margin,
        margin_percent=percentage(margin, current_revenue),
    )
