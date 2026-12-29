"""Replay-safe, conflict-aware two-way Xero reconciliation."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID, uuid4

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.accounting.sync import AccountingSync
from app.accounting.xero import ROUNDING_LINE_DESCRIPTION, XeroAdapter
from app.models import (
    AccountingContact,
    AccountingInvoice,
    AccountingPayment,
    AccountingProvider,
    AccountingSupplierInvoice,
    Contact,
    Invoice,
    InvoiceLineItem,
    Payment,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from app.rls import set_tenant_in_session

if TYPE_CHECKING:
    from app.accounting.base import UpsertResult

logger = structlog.get_logger("app.accounting.xero_sync")
_KEY_REUSE_WINDOW = timedelta(minutes=5)
_ZERO = Decimal("0.00")
_MAPPING_COLUMNS = {
    "contacts": (AccountingContact, "contact_id"),
    "invoices": (AccountingInvoice, "invoice_id"),
    "payments": (AccountingPayment, "payment_id"),
    "supplier_invoices": (AccountingSupplierInvoice, "supplier_invoice_id"),
}


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except Exception:
        return _ZERO


def _money(value: Any) -> str:
    return format(_decimal(value).quantize(_ZERO), ".2f")


def _fingerprint(value: dict[str, Any]) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    text = str(value)
    if text.startswith("/Date("):
        try:
            milliseconds = int(text[6:].split("+", 1)[0].split("-", 1)[0].rstrip(")/"))
            return datetime.fromtimestamp(milliseconds / 1000, UTC).replace(tzinfo=None)
        except (ValueError, TypeError):
            return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed
    except ValueError:
        return None


def _remote_datetime(remote: dict[str, Any], key: str) -> datetime | None:
    return _parse_datetime(remote.get(f"{key}String") or remote.get(key))


def _date(value: datetime | None) -> str | None:
    return value.date().isoformat() if value else None


def _state(mapping: Any) -> dict[str, Any]:
    return dict(mapping.sync_state or {})


def _set_state(mapping: Any, state: dict[str, Any]) -> None:
    mapping.sync_state = state


def _stats() -> dict[str, Any]:
    return {
        "created": 0,
        "updated": 0,
        "imported": 0,
        "skipped": 0,
        "conflicts": 0,
        "errors": [],
    }


def _error(stats: dict[str, Any], key: str, record_id: Any, exc: Exception) -> None:
    stats["errors"].append({key: str(record_id), "error": str(exc)[:1000]})


def _remote_contact_fp(remote: dict[str, Any]) -> str:
    phones = remote.get("Phones") or []
    phone = next(
        (
            item.get("PhoneNumber")
            for item in phones
            if item.get("PhoneType") in {"MOBILE", "DEFAULT"} and item.get("PhoneNumber")
        ),
        None,
    )
    return _fingerprint(_contact_shape(remote.get("Name"), remote.get("EmailAddress"), phone))


def _contact_shape(name: Any, email: Any, phone: Any) -> dict[str, Any]:
    return {
        "name": str(name or "").strip(),
        "email": str(email or "").strip().lower(),
        "phone": str(phone or "").strip(),
    }


def _local_contact_fp(contact: Contact) -> str:
    return _fingerprint(_contact_shape(contact.name, contact.email, contact.phone))


def _remote_status(status: Any) -> str:
    return {
        "DRAFT": "draft",
        "SUBMITTED": "draft",
        "AUTHORISED": "sent",
        "PAID": "paid",
        "VOIDED": "cancelled",
        "DELETED": "cancelled",
    }.get(str(status or "DRAFT").upper(), "draft")


def _remote_bill_status(status: Any) -> str:
    return {
        "DRAFT": "draft",
        "SUBMITTED": "draft",
        "AUTHORISED": "authorised",
        "PAID": "paid",
        "VOIDED": "voided",
        "DELETED": "voided",
    }.get(str(status or "DRAFT").upper(), "draft")


def _remote_lines(remote: dict[str, Any]) -> tuple[list[dict[str, Any]], Decimal]:
    lines: list[dict[str, Any]] = []
    rounding = _ZERO
    for line in remote.get("LineItems") or []:
        quantity = _decimal(line.get("Quantity") or 1)
        unit = _decimal(line.get("UnitAmount"))
        total = _decimal(
            line.get("LineAmount") if line.get("LineAmount") is not None else quantity * unit
        )
        if line.get("Description") == ROUNDING_LINE_DESCRIPTION:
            rounding += total
            continue
        lines.append(
            {
                "description": str(line.get("Description") or "").strip(),
                "quantity": format(quantity.normalize(), "f"),
                "unit_price": format(unit.quantize(Decimal("0.0001")), ".4f"),
                "total": _money(total),
            }
        )
    return lines, rounding


def _local_invoice_shape(invoice: Invoice, contact_provider_id: str) -> dict[str, Any]:
    return {
        "contact_id": contact_provider_id,
        "invoice_number": invoice.invoice_number,
        "status": invoice.status,
        "issue_date": _date(invoice.issue_date),
        "due_date": _date(invoice.due_date),
        "subtotal": _money(invoice.subtotal),
        "vat_amount": _money(invoice.vat_amount),
        "total": _money(invoice.total),
        "rounding": _money(invoice.rounding_adjustment),
        "lines": [
            {
                "description": line.description.strip(),
                "quantity": format(Decimal(str(line.quantity)).normalize(), "f"),
                "unit_price": format(
                    Decimal(str(line.unit_price)).quantize(Decimal("0.0001")), ".4f"
                ),
                "total": _money(line.total),
            }
            for line in invoice.line_items
        ],
    }


def _remote_invoice_shape(remote: dict[str, Any], contact_provider_id: str) -> dict[str, Any]:
    lines, rounding = _remote_lines(remote)
    subtotal = _decimal(remote.get("SubTotal")) - rounding
    return {
        "contact_id": contact_provider_id,
        "invoice_number": str(
            remote.get("InvoiceNumber") or f"XERO-{str(remote.get('InvoiceID'))[:8]}"
        ),
        "status": _remote_status(remote.get("Status")),
        "issue_date": _date(_remote_datetime(remote, "Date")),
        "due_date": _date(_remote_datetime(remote, "DueDate")),
        "subtotal": _money(subtotal),
        "vat_amount": _money(remote.get("TotalTax")),
        "total": _money(remote.get("Total")),
        "rounding": _money(rounding),
        "lines": lines,
    }


def _local_payment_shape(payment: Payment, invoice_provider_id: str) -> dict[str, Any]:
    return {
        "invoice_id": invoice_provider_id,
        "amount": _money(payment.amount),
        "status": "deleted" if payment.status == "deleted" else "completed",
        "paid_at": _date(payment.paid_at),
    }


def _remote_payment_shape(remote: dict[str, Any]) -> dict[str, Any]:
    invoice = remote.get("Invoice") or {}
    return {
        "invoice_id": str(invoice.get("InvoiceID") or ""),
        "amount": _money(remote.get("Amount")),
        "status": "deleted" if str(remote.get("Status", "")).upper() == "DELETED" else "completed",
        "paid_at": _date(_remote_datetime(remote, "Date")),
    }


def _local_bill_shape(bill: SupplierInvoice) -> dict[str, Any]:
    return {
        "supplier_name": bill.supplier_name.strip().lower(),
        "invoice_number": bill.invoice_number,
        "job_id": str(bill.job_id or ""),
        "status": bill.status,
        "issue_date": bill.issue_date.isoformat(),
        "due_date": bill.due_date.isoformat() if bill.due_date else None,
        "subtotal": _money(bill.subtotal),
        "vat_amount": _money(bill.vat_amount),
        "total": _money(bill.total),
        "lines": [
            {
                "description": line.description.strip(),
                "quantity": format(Decimal(str(line.quantity)).normalize(), "f"),
                "unit_cost": format(
                    Decimal(str(line.unit_cost)).quantize(Decimal("0.0001")), ".4f"
                ),
                "total": _money(line.total),
            }
            for line in bill.lines
        ],
    }


def _remote_bill_shape(remote: dict[str, Any], job_id: UUID | None) -> dict[str, Any]:
    lines, _ = _remote_lines(remote)
    return {
        "supplier_name": str((remote.get("Contact") or {}).get("Name") or "Xero supplier")
        .strip()
        .lower(),
        "invoice_number": str(
            remote.get("InvoiceNumber") or f"XERO-BILL-{str(remote.get('InvoiceID'))[:8]}"
        ),
        "job_id": str(job_id or ""),
        "status": _remote_bill_status(remote.get("Status")),
        "issue_date": _date(_remote_datetime(remote, "Date")),
        "due_date": _date(_remote_datetime(remote, "DueDate")),
        "subtotal": _money(remote.get("SubTotal")),
        "vat_amount": _money(remote.get("TotalTax")),
        "total": _money(remote.get("Total")),
        "lines": [
            {
                "description": line["description"],
                "quantity": line["quantity"],
                "unit_cost": line["unit_price"],
                "total": line["total"],
            }
            for line in lines
        ],
    }


class XeroSync:
    """One complete pull-then-push reconciliation for a Xero organisation."""

    def __init__(self, db: Any, tenant_id: UUID, provider: AccountingProvider) -> None:
        self.db = db
        self.tenant_id = tenant_id
        self.provider = provider
        self.adapter = XeroAdapter()
        self._token_service = AccountingSync(db, tenant_id, provider)
        self._remote_contacts: list[dict[str, Any]] = []

    async def _account_id(self) -> str:
        if not self.provider.provider_account_id:
            raise ValueError("Xero organisation is not selected")
        return self.provider.provider_account_id

    async def _mapping_local(self, model: Any, column: str, local_id: UUID) -> Any:
        result = await self.db.execute(
            select(model).where(
                model.tenant_id == self.tenant_id,
                model.provider == "xero",
                getattr(model, column) == local_id,
            )
        )
        return result.scalar_one_or_none()

    async def _mapping_remote(self, model: Any, provider_id: str) -> Any:
        result = await self.db.execute(
            select(model).where(
                model.tenant_id == self.tenant_id,
                model.provider == "xero",
                model.provider_id == provider_id,
            )
        )
        return result.scalar_one_or_none()

    async def _new_mapping(
        self,
        model: Any,
        column: str,
        local_id: UUID,
        provider_id: str,
        new_local: bool,
    ) -> Any:
        mapping = model(
            tenant_id=self.tenant_id,
            provider="xero",
            provider_id=provider_id,
            sync_state={"status": "importing" if new_local else "adopting"},
            **{column: local_id},
        )
        self.db.add(mapping)
        await self.db.flush()
        return mapping

    async def _get_or_create_local_mapping(self, model: Any, column: str, local_id: UUID) -> Any:
        mapping = await self._mapping_local(model, column, local_id)
        if mapping is None:
            mapping = model(tenant_id=self.tenant_id, provider="xero", **{column: local_id})
            self.db.add(mapping)
            await self.db.flush()
        return mapping

    def _decide(self, mapping: Any, local_fp: str, remote_fp: str, remote: dict[str, Any]) -> str:
        state = _state(mapping)
        if state.get("status") == "conflict":
            return "conflict"
        previous_remote = state.get("remote_fingerprint")
        previous_local = state.get("local_fingerprint")
        state["remote_snapshot"] = remote
        state["remote_updated_at"] = str(
            remote.get("UpdatedDateUTCString") or remote.get("UpdatedDateUTC") or ""
        )
        if previous_remote == remote_fp:
            _set_state(mapping, state)
            return "none"
        if (
            state.get("status") in {"importing", "pending_remote"}
            or previous_local == local_fp
            or remote_fp == local_fp
        ):
            _set_state(mapping, state)
            return "apply"
        state.update(
            status="conflict",
            last_error="Changed in both MyTradePortal and Xero; choose which version to keep",
            remote_fingerprint=remote_fp,
        )
        _set_state(mapping, state)
        return "conflict"

    def _applied(self, mapping: Any, local_fp: str, remote_fp: str, remote: dict[str, Any]) -> None:
        state = _state(mapping)
        state.update(
            local_fingerprint=local_fp,
            remote_fingerprint=remote_fp,
            remote_snapshot=remote,
            status="synced",
            last_error=None,
            last_synced_at=datetime.utcnow().isoformat(),
        )
        _set_state(mapping, state)

    def _mutation_key(self, mapping: Any, fingerprint: str) -> str:
        state = _state(mapping)
        outbound = dict(state.get("outbound") or {})
        created_at = _parse_datetime(outbound.get("created_at"))
        now = datetime.utcnow()
        if (
            outbound.get("fingerprint") == fingerprint
            and outbound.get("key")
            and created_at is not None
            and now - created_at < _KEY_REUSE_WINDOW
        ):
            return str(outbound["key"])
        key = "".join(uuid4().hex for _ in range(4))
        state["outbound"] = {
            "key": key,
            "fingerprint": fingerprint,
            "created_at": now.isoformat(),
        }
        state["status"] = "pending"
        _set_state(mapping, state)
        return key

    def _pushed(self, mapping: Any, local_fp: str, result: UpsertResult, remote_fp: str) -> None:
        mapping.provider_id = result.provider_id
        state = _state(mapping)
        state.update(
            local_fingerprint=local_fp,
            remote_fingerprint=remote_fp,
            remote_snapshot=result.payload or {},
            status="synced",
            last_error=None,
            last_synced_at=datetime.utcnow().isoformat(),
        )
        _set_state(mapping, state)

    def _failed(self, mapping: Any, exc: Exception) -> None:
        state = _state(mapping)
        state.update(status="error", last_error=str(exc)[:1000])
        _set_state(mapping, state)

    async def sync_all(self) -> dict[str, Any]:
        await set_tenant_in_session(self.db, self.tenant_id)
        self.provider.last_sync_status = "in_progress"
        self.provider.last_sync_error = None
        await self.db.flush()
        summary = {
            "contacts": _stats(),
            "invoices": _stats(),
            "payments": _stats(),
            "supplier_invoices": _stats(),
        }
        try:
            token = await self._token_service.ensure_access_token()
            account_id = await self._account_id()
            self._remote_contacts = await self.adapter.list_contacts(token, account_id)
            await self._pull_contacts(self._remote_contacts, summary["contacts"])
            sales = await self.adapter.list_invoices(token, account_id, "ACCREC")
            await self._pull_invoices(sales, summary["invoices"])
            payments = await self.adapter.list_payments(token, account_id)
            await self._pull_payments(payments, summary["payments"])
            bills = await self.adapter.list_invoices(token, account_id, "ACCPAY")
            await self._pull_bills(bills, summary["supplier_invoices"])
            await self._push_contacts(token, account_id, summary["contacts"])
            await self._push_invoices(token, account_id, summary["invoices"])
            await self._push_payments(token, account_id, summary["payments"])
            await self._push_bills(token, account_id, summary["supplier_invoices"])
            has_errors = any(stats["errors"] or stats["conflicts"] for stats in summary.values())
            self.provider.last_sync_status = "partial" if has_errors else "ok"
            self.provider.last_sync_error = _summary_error(summary) if has_errors else None
            self.provider.last_sync_at = datetime.utcnow()
            await self.db.flush()
            return summary
        except Exception as exc:
            self.provider.last_sync_status = "error"
            self.provider.last_sync_error = str(exc)[:1000]
            self.provider.last_sync_at = datetime.utcnow()
            await self.db.flush()
            raise

    async def sync_remote(self, resource_type: str, provider_id: str) -> None:
        """Fetch and apply one webhook resource without triggering an outbound echo."""
        await set_tenant_in_session(self.db, self.tenant_id)
        token = await self._token_service.ensure_access_token()
        account_id = await self._account_id()
        kind = resource_type.lower()
        stats = _stats()
        if kind == "contact":
            remote = await self.adapter.get_contact(token, account_id, provider_id)
            if remote:
                self._remote_contacts = [remote]
                await self._pull_contacts([remote], stats)
        elif kind == "invoice":
            remote = await self.adapter.get_invoice(token, account_id, provider_id)
            if remote:
                if remote.get("Type") == "ACCPAY":
                    await self._pull_bills([remote], stats)
                else:
                    await self._pull_invoices([remote], stats)
        elif kind == "payment":
            remote = await self.adapter.get_payment(token, account_id, provider_id)
            if remote:
                await self._pull_payments([remote], stats)
        else:
            raise ValueError(f"Unsupported Xero webhook resource: {resource_type}")
        if stats["errors"]:
            raise ValueError(str(stats["errors"][0]["error"]))

    async def apply_remote_resolution(self, kind: str, mapping: Any) -> None:
        remote = _state(mapping).get("remote_snapshot")
        if not isinstance(remote, dict) or not remote:
            raise ValueError("No remote snapshot is available for this conflict")
        state = _state(mapping)
        state["status"] = "pending_remote"
        state.pop("remote_fingerprint", None)
        _set_state(mapping, state)
        stats = _stats()
        if kind == "contacts":
            await self._pull_contacts([remote], stats)
        elif kind == "invoices":
            await self._pull_invoices([remote], stats)
        elif kind == "payments":
            await self._pull_payments([remote], stats)
        elif kind == "supplier_invoices":
            await self._pull_bills([remote], stats)
        if stats["errors"]:
            raise ValueError(str(stats["errors"][0]["error"]))

    async def _pull_contacts(self, remotes: list[dict[str, Any]], stats: dict[str, Any]) -> None:
        for remote in remotes:
            provider_id = str(remote.get("ContactID") or "")
            if not provider_id:
                continue
            if remote.get("IsSupplier") is True and remote.get("IsCustomer") is not True:
                continue
            try:
                mapping = await self._mapping_remote(AccountingContact, provider_id)
                contact = await self.db.get(Contact, mapping.contact_id) if mapping else None
                created = False
                if contact is None:
                    contact = await self._match_contact(remote)
                if contact is None:
                    contact = Contact(
                        tenant_id=self.tenant_id,
                        name=str(remote.get("Name") or "Xero customer"),
                        email=remote.get("EmailAddress"),
                    )
                    self.db.add(contact)
                    await self.db.flush()
                    created = True
                if mapping is None:
                    mapping = await self._new_mapping(
                        AccountingContact, "contact_id", contact.id, provider_id, created
                    )
                local_fp = _local_contact_fp(contact)
                remote_fp = _remote_contact_fp(remote)
                decision = self._decide(mapping, local_fp, remote_fp, remote)
                if decision == "conflict":
                    stats["conflicts"] += 1
                elif decision == "apply":
                    shape = _contact_shape(remote.get("Name"), remote.get("EmailAddress"), None)
                    phones = remote.get("Phones") or []
                    phone = next(
                        (
                            item.get("PhoneNumber")
                            for item in phones
                            if item.get("PhoneType") in {"MOBILE", "DEFAULT"}
                        ),
                        None,
                    )
                    contact.name = shape["name"] or contact.name
                    contact.email = shape["email"] or None
                    contact.phone = str(phone or "") or None
                    contact.is_blocked = False
                    await self.db.flush()
                    self._applied(mapping, _local_contact_fp(contact), remote_fp, remote)
                    stats["imported" if created else "updated"] += 1
                else:
                    stats["skipped"] += 1
            except Exception as exc:
                _error(stats, "provider_id", provider_id, exc)

    async def _match_contact(self, remote: dict[str, Any]) -> Contact | None:
        email = str(remote.get("EmailAddress") or "").strip().lower()
        name = str(remote.get("Name") or "").strip().lower()
        contacts = list(
            (
                await self.db.execute(
                    select(Contact).where(
                        Contact.tenant_id == self.tenant_id, Contact.is_blocked.is_(False)
                    )
                )
            )
            .scalars()
            .all()
        )
        if email:
            match = next((row for row in contacts if (row.email or "").lower() == email), None)
            if match:
                return cast("Contact", match)
        match = next((row for row in contacts if row.name.strip().lower() == name), None)
        return cast("Contact | None", match) if name else None

    async def _pull_invoices(self, remotes: list[dict[str, Any]], stats: dict[str, Any]) -> None:
        for remote in remotes:
            provider_id = str(remote.get("InvoiceID") or "")
            if not provider_id or remote.get("Type") != "ACCREC":
                continue
            try:
                remote_contact = remote.get("Contact") or {}
                contact_mapping = await self._mapping_remote(
                    AccountingContact, str(remote_contact.get("ContactID") or "")
                )
                if contact_mapping is None:
                    await self._pull_contacts([remote_contact], stats)
                    contact_mapping = await self._mapping_remote(
                        AccountingContact, str(remote_contact.get("ContactID") or "")
                    )
                if contact_mapping is None:
                    raise ValueError("Xero invoice contact could not be reconciled")
                contact = await self.db.get(Contact, contact_mapping.contact_id)
                if contact is None:
                    raise ValueError("Mapped contact no longer exists")
                mapping = await self._mapping_remote(AccountingInvoice, provider_id)
                invoice = await self.db.get(Invoice, mapping.invoice_id) if mapping else None
                created = False
                if invoice is None:
                    invoice = await self._match_invoice(remote)
                if invoice is None:
                    invoice = Invoice(
                        tenant_id=self.tenant_id,
                        contact_id=contact.id,
                        invoice_number=str(
                            remote.get("InvoiceNumber") or f"XERO-{provider_id[:8]}"
                        ),
                    )
                    self.db.add(invoice)
                    await self.db.flush()
                    created = True
                if mapping is None:
                    mapping = await self._new_mapping(
                        AccountingInvoice, "invoice_id", invoice.id, provider_id, created
                    )
                await self.db.refresh(invoice, ["line_items"])
                local_fp = _fingerprint(
                    _local_invoice_shape(invoice, str(remote_contact.get("ContactID")))
                )
                remote_shape = _remote_invoice_shape(remote, str(remote_contact.get("ContactID")))
                remote_fp = _fingerprint(remote_shape)
                decision = self._decide(mapping, local_fp, remote_fp, remote)
                if decision == "conflict":
                    stats["conflicts"] += 1
                elif decision == "apply":
                    await self._apply_invoice(invoice, contact, remote, remote_shape)
                    await self.db.flush()
                    local_fp = _fingerprint(
                        _local_invoice_shape(invoice, str(remote_contact.get("ContactID")))
                    )
                    self._applied(mapping, local_fp, remote_fp, remote)
                    stats["imported" if created else "updated"] += 1
                else:
                    stats["skipped"] += 1
            except Exception as exc:
                _error(stats, "provider_id", provider_id, exc)

    async def _match_invoice(self, remote: dict[str, Any]) -> Invoice | None:
        reference = str(remote.get("Reference") or "")
        if reference.startswith("MTP-INVOICE:"):
            try:
                local_id = UUID(reference.split(":", 1)[1])
            except ValueError:
                pass
            else:
                local = await self.db.get(Invoice, local_id)
                if local is not None and local.tenant_id == self.tenant_id:
                    return cast("Invoice", local)
        number = remote.get("InvoiceNumber")
        if not number:
            return None
        matched = await self.db.scalar(
            select(Invoice).where(
                Invoice.tenant_id == self.tenant_id,
                Invoice.invoice_number == str(number),
            )
        )
        return cast("Invoice | None", matched)

    async def _apply_invoice(
        self,
        invoice: Invoice,
        contact: Contact,
        remote: dict[str, Any],
        shape: dict[str, Any],
    ) -> None:
        invoice.contact_id = contact.id
        invoice.invoice_number = str(shape["invoice_number"])
        invoice.status = str(shape["status"])
        issue = _remote_datetime(remote, "Date")
        invoice.issue_date = issue or invoice.issue_date or datetime.utcnow()
        invoice.due_date = _remote_datetime(remote, "DueDate")
        invoice.subtotal = _decimal(shape["subtotal"])
        invoice.vat_amount = _decimal(shape["vat_amount"])
        invoice.total = _decimal(shape["total"])
        invoice.rounding_adjustment = _decimal(shape["rounding"])
        invoice.vat_rate = (
            (invoice.vat_amount / invoice.subtotal).quantize(Decimal("0.0001"))
            if invoice.subtotal
            else _ZERO
        )
        invoice.line_items = [
            InvoiceLineItem(
                tenant_id=self.tenant_id,
                description=line["description"],
                quantity=_decimal(line["quantity"]),
                unit_price=_decimal(line["unit_price"]),
                total=_decimal(line["total"]),
            )
            for line in shape["lines"]
        ]
        if invoice.status == "paid":
            invoice.paid_at = _remote_datetime(remote, "FullyPaidOnDate") or datetime.utcnow()
            invoice.paid_via = "xero"
        elif invoice.paid_via == "xero":
            invoice.paid_at = None
            invoice.paid_via = None

    async def _pull_payments(self, remotes: list[dict[str, Any]], stats: dict[str, Any]) -> None:
        for remote in remotes:
            provider_id = str(remote.get("PaymentID") or "")
            remote_invoice = remote.get("Invoice") or {}
            if remote_invoice.get("Type") not in {None, "ACCREC"}:
                continue
            try:
                invoice_mapping = await self._mapping_remote(
                    AccountingInvoice, str(remote_invoice.get("InvoiceID") or "")
                )
                if invoice_mapping is None:
                    raise ValueError("Xero payment invoice has not been reconciled")
                mapping = await self._mapping_remote(AccountingPayment, provider_id)
                payment = await self.db.get(Payment, mapping.payment_id) if mapping else None
                created = False
                if payment is None:
                    payment = await self.db.scalar(
                        select(Payment).where(
                            Payment.tenant_id == self.tenant_id,
                            Payment.provider_transaction_id == provider_id,
                        )
                    )
                if payment is None:
                    reference = str(remote.get("Reference") or "")
                    if reference.startswith("MTP-PAYMENT:"):
                        try:
                            local_id = UUID(reference.split(":", 1)[1])
                        except ValueError:
                            pass
                        else:
                            candidate = await self.db.get(Payment, local_id)
                            if candidate is not None and candidate.tenant_id == self.tenant_id:
                                payment = candidate
                if payment is None:
                    payment = Payment(
                        tenant_id=self.tenant_id,
                        invoice_id=invoice_mapping.invoice_id,
                        amount=_decimal(remote.get("Amount")),
                        currency_code=str(remote.get("CurrencyCode") or "GBP"),
                        status=(
                            "deleted"
                            if str(remote.get("Status", "")).upper() == "DELETED"
                            else "completed"
                        ),
                        provider="xero",
                        provider_transaction_id=provider_id,
                        provider_payload=remote,
                        paid_at=_remote_datetime(remote, "Date"),
                    )
                    self.db.add(payment)
                    await self.db.flush()
                    created = True
                if mapping is None:
                    mapping = await self._new_mapping(
                        AccountingPayment, "payment_id", payment.id, provider_id, created
                    )
                local_fp = _fingerprint(
                    _local_payment_shape(payment, str(remote_invoice.get("InvoiceID") or ""))
                )
                remote_shape = _remote_payment_shape(remote)
                remote_fp = _fingerprint(remote_shape)
                decision = self._decide(mapping, local_fp, remote_fp, remote)
                if decision == "conflict":
                    stats["conflicts"] += 1
                elif decision == "apply":
                    payment.invoice_id = invoice_mapping.invoice_id
                    payment.amount = _decimal(remote_shape["amount"])
                    payment.currency_code = str(remote.get("CurrencyCode") or "GBP")
                    payment.status = (
                        "deleted" if remote_shape["status"] == "deleted" else "completed"
                    )
                    payment.provider = "xero"
                    payment.provider_transaction_id = provider_id
                    payment.provider_payload = remote
                    payment.paid_at = _remote_datetime(remote, "Date")
                    await self.db.flush()
                    await self._settle_invoice(invoice_mapping.invoice_id)
                    local_fp = _fingerprint(
                        _local_payment_shape(payment, str(remote_invoice.get("InvoiceID") or ""))
                    )
                    self._applied(mapping, local_fp, remote_fp, remote)
                    stats["imported" if created else "updated"] += 1
                else:
                    stats["skipped"] += 1
            except Exception as exc:
                _error(stats, "provider_id", provider_id, exc)

    async def _settle_invoice(self, invoice_id: UUID) -> None:
        invoice = await self.db.get(Invoice, invoice_id)
        if invoice is None:
            return
        total = await self.db.scalar(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.tenant_id == self.tenant_id,
                Payment.invoice_id == invoice_id,
                Payment.status == "completed",
            )
        )
        paid = _decimal(total) >= _decimal(invoice.total) and _decimal(invoice.total) > 0
        if paid:
            invoice.status = "paid"
            invoice.paid_via = "xero"
            latest = await self.db.scalar(
                select(func.max(Payment.paid_at)).where(
                    Payment.invoice_id == invoice_id,
                    Payment.status == "completed",
                )
            )
            invoice.paid_at = latest or datetime.utcnow()
        elif invoice.paid_via == "xero":
            invoice.status = "sent"
            invoice.paid_at = None
            invoice.paid_via = None

    async def _pull_bills(self, remotes: list[dict[str, Any]], stats: dict[str, Any]) -> None:
        for remote in remotes:
            provider_id = str(remote.get("InvoiceID") or "")
            if not provider_id or remote.get("Type") != "ACCPAY":
                continue
            try:
                job_id = await self._job_from_reference(str(remote.get("Reference") or ""))
                mapping = await self._mapping_remote(AccountingSupplierInvoice, provider_id)
                bill = (
                    await self.db.get(SupplierInvoice, mapping.supplier_invoice_id)
                    if mapping
                    else None
                )
                created = False
                if bill is None:
                    bill = await self._match_bill(remote)
                if bill is None:
                    issue_date = _remote_datetime(remote, "Date") or datetime.utcnow()
                    due_date = _remote_datetime(remote, "DueDate")
                    subtotal = _decimal(remote.get("SubTotal"))
                    bill = SupplierInvoice(
                        tenant_id=self.tenant_id,
                        job_id=job_id,
                        supplier_name=str(
                            (remote.get("Contact") or {}).get("Name") or "Xero supplier"
                        ),
                        invoice_number=str(
                            remote.get("InvoiceNumber") or f"XERO-BILL-{provider_id[:8]}"
                        ),
                        issue_date=issue_date.date(),
                        due_date=due_date.date() if due_date else None,
                        status=_remote_bill_status(remote.get("Status")),
                        currency_code=str(remote.get("CurrencyCode") or "GBP"),
                        subtotal=subtotal,
                        vat_rate=(
                            (_decimal(remote.get("TotalTax")) / subtotal).quantize(
                                Decimal("0.0001")
                            )
                            if subtotal
                            else _ZERO
                        ),
                        vat_amount=_decimal(remote.get("TotalTax")),
                        total=_decimal(remote.get("Total")),
                        source="xero",
                    )
                    self.db.add(bill)
                    await self.db.flush()
                    created = True
                if mapping is None:
                    mapping = await self._new_mapping(
                        AccountingSupplierInvoice,
                        "supplier_invoice_id",
                        bill.id,
                        provider_id,
                        created,
                    )
                await self.db.refresh(bill, ["lines"])
                local_fp = _fingerprint(_local_bill_shape(bill))
                remote_shape = _remote_bill_shape(remote, job_id)
                remote_fp = _fingerprint(remote_shape)
                decision = self._decide(mapping, local_fp, remote_fp, remote)
                if decision == "conflict":
                    stats["conflicts"] += 1
                elif decision == "apply":
                    self._apply_bill(bill, remote, remote_shape, job_id)
                    await self.db.flush()
                    local_fp = _fingerprint(_local_bill_shape(bill))
                    self._applied(mapping, local_fp, remote_fp, remote)
                    stats["imported" if created else "updated"] += 1
                else:
                    stats["skipped"] += 1
            except Exception as exc:
                _error(stats, "provider_id", provider_id, exc)

    async def _job_from_reference(self, reference: str) -> UUID | None:
        marker = "MTP-JOB:"
        if marker not in reference:
            return None
        raw = reference.split(marker, 1)[1].split(";", 1)[0]
        try:
            job_id = UUID(raw)
        except ValueError:
            return None
        from app.models import Job

        job = await self.db.get(Job, job_id)
        return job_id if job is not None and job.tenant_id == self.tenant_id else None

    async def _match_bill(self, remote: dict[str, Any]) -> SupplierInvoice | None:
        reference = str(remote.get("Reference") or "")
        if "MTP-SUPPLIER:" in reference:
            try:
                local_id = UUID(reference.split("MTP-SUPPLIER:", 1)[1].split(";", 1)[0])
            except ValueError:
                pass
            else:
                local = await self.db.get(SupplierInvoice, local_id)
                if local is not None and local.tenant_id == self.tenant_id:
                    return cast("SupplierInvoice", local)
        number = remote.get("InvoiceNumber")
        supplier = str((remote.get("Contact") or {}).get("Name") or "").strip()
        if not number or not supplier:
            return None
        rows = list(
            (
                await self.db.execute(
                    select(SupplierInvoice).where(
                        SupplierInvoice.tenant_id == self.tenant_id,
                        SupplierInvoice.invoice_number == str(number),
                    )
                )
            )
            .scalars()
            .all()
        )
        matched = next(
            (row for row in rows if row.supplier_name.strip().lower() == supplier.lower()), None
        )
        return cast("SupplierInvoice | None", matched)

    def _apply_bill(
        self,
        bill: SupplierInvoice,
        remote: dict[str, Any],
        shape: dict[str, Any],
        job_id: UUID | None,
    ) -> None:
        bill.job_id = job_id if job_id is not None else bill.job_id
        bill.supplier_name = str((remote.get("Contact") or {}).get("Name") or bill.supplier_name)
        bill.invoice_number = str(shape["invoice_number"])
        bill.status = str(shape["status"])
        issue_date = _remote_datetime(remote, "Date")
        due_date = _remote_datetime(remote, "DueDate")
        bill.issue_date = issue_date.date() if issue_date else bill.issue_date
        bill.due_date = due_date.date() if due_date else None
        bill.subtotal = _decimal(shape["subtotal"])
        bill.vat_amount = _decimal(shape["vat_amount"])
        bill.total = _decimal(shape["total"])
        bill.vat_rate = (
            (bill.vat_amount / bill.subtotal).quantize(Decimal("0.0001"))
            if bill.subtotal
            else _ZERO
        )
        bill.currency_code = str(remote.get("CurrencyCode") or "GBP")
        bill.source = "xero"
        bill.lines = [
            SupplierInvoiceLine(
                tenant_id=self.tenant_id,
                description=line["description"],
                category="materials",
                quantity=_decimal(line["quantity"]),
                unit_cost=_decimal(line["unit_cost"]),
                total=_decimal(line["total"]),
            )
            for line in shape["lines"]
        ]
        if not bill.lines and bill.subtotal:
            bill.lines = [
                SupplierInvoiceLine(
                    tenant_id=self.tenant_id,
                    description="Imported wholesaler bill",
                    category="materials",
                    quantity=Decimal("1"),
                    unit_cost=bill.subtotal,
                    total=bill.subtotal,
                )
            ]

    async def _push_contacts(self, token: str, account_id: str, stats: dict[str, Any]) -> None:
        contacts = list(
            (
                await self.db.execute(
                    select(Contact).where(
                        Contact.tenant_id == self.tenant_id, Contact.is_blocked.is_(False)
                    )
                )
            )
            .scalars()
            .all()
        )
        for contact in contacts:
            mapping = await self._get_or_create_local_mapping(
                AccountingContact, "contact_id", contact.id
            )
            local_fp = _local_contact_fp(contact)
            if not self._needs_push(mapping, local_fp, stats):
                continue
            try:
                if mapping.provider_id is None:
                    adopted = self._find_remote_contact(contact)
                    if adopted:
                        mapping.provider_id = str(adopted["ContactID"])
                key = self._mutation_key(mapping, local_fp)
                await self.db.flush()
                result = await self.adapter.upsert_contact(
                    token,
                    account_id,
                    contact,
                    provider_id=mapping.provider_id,
                    idempotency_key=key,
                )
                remote = result.payload or {}
                remote_fp = _remote_contact_fp(remote) if remote else local_fp
                created = not _state(mapping).get("remote_snapshot")
                self._pushed(mapping, local_fp, result, remote_fp)
                stats["created" if created else "updated"] += 1
            except Exception as exc:
                self._failed(mapping, exc)
                _error(stats, "contact_id", contact.id, exc)

    def _find_remote_contact(self, contact: Contact) -> dict[str, Any] | None:
        email = (contact.email or "").lower()
        if email:
            match = next(
                (
                    remote
                    for remote in self._remote_contacts
                    if str(remote.get("EmailAddress") or "").lower() == email
                ),
                None,
            )
            if match:
                return match
        return next(
            (
                remote
                for remote in self._remote_contacts
                if str(remote.get("Name") or "").strip().lower() == contact.name.strip().lower()
            ),
            None,
        )

    def _needs_push(self, mapping: Any, local_fp: str, stats: dict[str, Any]) -> bool:
        state = _state(mapping)
        if state.get("status") == "conflict":
            return False
        if state.get("local_fingerprint") == local_fp:
            stats["skipped"] += 1
            return False
        return True

    async def _push_invoices(self, token: str, account_id: str, stats: dict[str, Any]) -> None:
        invoices = list(
            (
                await self.db.execute(
                    select(Invoice)
                    .options(selectinload(Invoice.line_items))
                    .where(
                        Invoice.tenant_id == self.tenant_id,
                        Invoice.status.in_(["sent", "paid", "cancelled", "refunded"]),
                    )
                )
            )
            .scalars()
            .all()
        )
        for invoice in invoices:
            mapping = await self._get_or_create_local_mapping(
                AccountingInvoice, "invoice_id", invoice.id
            )
            if mapping.provider_id is None and invoice.status not in {"sent", "paid"}:
                stats["skipped"] += 1
                continue
            contact_mapping = await self._mapping_local(
                AccountingContact, "contact_id", invoice.contact_id
            )
            if contact_mapping is None or not contact_mapping.provider_id:
                stats["skipped"] += 1
                continue
            local_shape = _local_invoice_shape(invoice, contact_mapping.provider_id)
            local_fp = _fingerprint(local_shape)
            if not self._needs_push(mapping, local_fp, stats):
                continue
            try:
                remote_before = _state(mapping).get("remote_snapshot") or {}
                if mapping.provider_id and remote_before.get("Status") == "PAID":
                    raise ValueError(
                        "Paid Xero invoices have restricted edits; reconcile the change in Xero"
                    )
                if mapping.provider_id is None:
                    remote_match = await self._match_invoice_as_remote(invoice)
                    if remote_match:
                        mapping.provider_id = str(remote_match["InvoiceID"])
                        remote_before = remote_match
                key = self._mutation_key(mapping, local_fp)
                await self.db.flush()
                result = await self.adapter.upsert_invoice(
                    token,
                    account_id,
                    invoice,
                    invoice.line_items,
                    contact_mapping.provider_id,
                    provider_id=mapping.provider_id,
                    idempotency_key=key,
                    remote_payload=remote_before,
                )
                remote = result.payload or {}
                remote_shape = _remote_invoice_shape(remote, contact_mapping.provider_id)
                remote_fp = _fingerprint(remote_shape) if remote else local_fp
                created = not remote_before
                self._pushed(mapping, local_fp, result, remote_fp)
                stats["created" if created else "updated"] += 1
            except Exception as exc:
                self._failed(mapping, exc)
                _error(stats, "invoice_id", invoice.id, exc)

    async def _match_invoice_as_remote(self, invoice: Invoice) -> dict[str, Any] | None:
        token = await self._token_service.ensure_access_token()
        remote_rows = await self.adapter.list_invoices(token, await self._account_id(), "ACCREC")
        return next(
            (
                remote
                for remote in remote_rows
                if remote.get("Reference") == f"MTP-INVOICE:{invoice.id}"
                or remote.get("InvoiceNumber") == invoice.invoice_number
            ),
            None,
        )

    async def _push_payments(self, token: str, account_id: str, stats: dict[str, Any]) -> None:
        payments = list(
            (
                await self.db.execute(
                    select(Payment).where(
                        Payment.tenant_id == self.tenant_id, Payment.status == "completed"
                    )
                )
            )
            .scalars()
            .all()
        )
        for payment in payments:
            if payment.provider == "xero":
                stats["skipped"] += 1
                continue
            mapping = await self._get_or_create_local_mapping(
                AccountingPayment, "payment_id", payment.id
            )
            invoice_mapping = await self._mapping_local(
                AccountingInvoice, "invoice_id", payment.invoice_id
            )
            if invoice_mapping is None or not invoice_mapping.provider_id:
                stats["skipped"] += 1
                continue
            local_fp = _fingerprint(_local_payment_shape(payment, invoice_mapping.provider_id))
            if not self._needs_push(mapping, local_fp, stats):
                continue
            try:
                key = self._mutation_key(mapping, local_fp)
                await self.db.flush()
                result = await self.adapter.upsert_payment(
                    token,
                    account_id,
                    payment,
                    invoice_mapping.provider_id,
                    idempotency_key=key,
                    payment_account={
                        "id": self.provider.token_payload.get("payment_account_id"),
                        "code": self.provider.token_payload.get("payment_account_code"),
                    },
                )
                remote = result.payload or {}
                remote_fp = _fingerprint(_remote_payment_shape(remote)) if remote else local_fp
                created = not _state(mapping).get("remote_snapshot")
                self._pushed(mapping, local_fp, result, remote_fp)
                stats["created" if created else "updated"] += 1
            except Exception as exc:
                self._failed(mapping, exc)
                _error(stats, "payment_id", payment.id, exc)

    async def _push_bills(self, token: str, account_id: str, stats: dict[str, Any]) -> None:
        bills = list(
            (
                await self.db.execute(
                    select(SupplierInvoice)
                    .options(selectinload(SupplierInvoice.lines))
                    .where(SupplierInvoice.tenant_id == self.tenant_id)
                )
            )
            .scalars()
            .all()
        )
        for bill in bills:
            mapping = await self._get_or_create_local_mapping(
                AccountingSupplierInvoice, "supplier_invoice_id", bill.id
            )
            local_fp = _fingerprint(_local_bill_shape(bill))
            if not self._needs_push(mapping, local_fp, stats):
                continue
            try:
                remote_before = _state(mapping).get("remote_snapshot") or {}
                if mapping.provider_id and remote_before.get("Status") == "PAID":
                    raise ValueError(
                        "Paid Xero bills have restricted edits; reconcile the change in Xero"
                    )
                supplier = next(
                    (
                        remote
                        for remote in self._remote_contacts
                        if str(remote.get("Name") or "").strip().lower()
                        == bill.supplier_name.lower()
                    ),
                    None,
                )
                key = self._mutation_key(mapping, local_fp)
                await self.db.flush()
                contact_id = (
                    str(supplier["ContactID"])
                    if supplier
                    else await self.adapter.ensure_supplier_contact(
                        token,
                        account_id,
                        bill.supplier_name,
                        hashlib.sha256(f"{key}:contact".encode()).hexdigest(),
                    )
                )
                result = await self.adapter.upsert_supplier_invoice(
                    token,
                    account_id,
                    bill,
                    contact_id,
                    mapping.provider_id,
                    key,
                    remote_payload=remote_before,
                )
                remote = result.payload or {}
                remote_fp = (
                    _fingerprint(_remote_bill_shape(remote, bill.job_id)) if remote else local_fp
                )
                created = not remote_before
                self._pushed(mapping, local_fp, result, remote_fp)
                stats["created" if created else "updated"] += 1
            except Exception as exc:
                self._failed(mapping, exc)
                _error(stats, "supplier_invoice_id", bill.id, exc)


def _summary_error(summary: dict[str, Any]) -> str:
    return "; ".join(
        f"{kind}: {len(stats['errors'])} error(s), {stats['conflicts']} conflict(s)"
        for kind, stats in summary.items()
        if stats["errors"] or stats["conflicts"]
    )
