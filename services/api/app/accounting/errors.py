"""Accounting integration exceptions."""


class AccountingError(Exception):
    """Base class for accounting integration errors."""


class AccountingConfigError(AccountingError):
    """Raised when provider credentials or redirect URIs are not configured."""


class AccountingOAuthError(AccountingError):
    """Raised when OAuth token exchange or state validation fails."""


class AccountingProviderError(AccountingError):
    """Raised when a provider API call fails."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        provider: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.provider = provider


class AccountingSyncError(AccountingError):
    """Raised when a sync operation fails after exhausting retries."""

    def __init__(
        self,
        message: str,
        provider: str | None = None,
        partial: bool = False,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.partial = partial
