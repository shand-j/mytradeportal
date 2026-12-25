"""Provider-neutral accounting integration adapters (Xero, QuickBooks Online)."""

from app.accounting.base import AccountingAdapter, TokenResponse
from app.accounting.errors import (
    AccountingConfigError,
    AccountingError,
    AccountingOAuthError,
    AccountingProviderError,
    AccountingSyncError,
)
from app.accounting.quickbooks import QuickBooksAdapter
from app.accounting.sync import AccountingSync
from app.accounting.xero import XeroAdapter

__all__ = [
    "AccountingAdapter",
    "AccountingConfigError",
    "AccountingError",
    "AccountingOAuthError",
    "AccountingProviderError",
    "AccountingSync",
    "AccountingSyncError",
    "QuickBooksAdapter",
    "TokenResponse",
    "XeroAdapter",
]
