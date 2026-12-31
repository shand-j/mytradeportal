"""Security test configuration.

All values are read from environment variables so the same suite can run
locally, in CI, or against production without code changes.
"""

import os


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required for security tests")
    return value


class SecurityConfig:
    """Runtime settings for the security test suite.

    Values are read fresh on instantiation so tests can monkeypatch the
    environment and instantiate a new config.
    """

    def __init__(self) -> None:
        # Target environment
        self.environment: str = os.environ.get("SECURITY_ENVIRONMENT", "production")

        # Web / API endpoints
        self.web_base_url: str = os.environ.get("SECURITY_WEB_BASE_URL", "").rstrip("/")
        self.api_base_url: str = os.environ.get("SECURITY_API_BASE_URL", "").rstrip("/")
        self.admin_base_url: str = os.environ.get("SECURITY_ADMIN_BASE_URL", "").rstrip("/")

        # Primary tenant credentials (valid account)
        self.tenant_slug: str = os.environ.get("SECURITY_TENANT_SLUG", "")
        self.admin_email: str = os.environ.get("SECURITY_ADMIN_EMAIL", "")
        self.admin_password: str = os.environ.get("SECURITY_ADMIN_PASSWORD", "")

        # Secondary tenant for isolation tests
        self.secondary_tenant_slug: str = os.environ.get("SECURITY_SECONDARY_TENANT_SLUG", "")
        self.secondary_admin_email: str = os.environ.get("SECURITY_SECONDARY_ADMIN_EMAIL", "")
        self.secondary_admin_password: str = os.environ.get("SECURITY_SECONDARY_ADMIN_PASSWORD", "")

        # API tokens populated by fixtures during test runs
        self.primary_token: str | None = None
        self.secondary_token: str | None = None

    @property
    def is_local_synthetic(self) -> bool:
        """True when the target is a local/synthetic stack.

        Some controls (HTTPS, Secure cookies, production admin service) cannot
        be meaningfully verified against a local HTTP target and are skipped.
        """
        env = self.environment.strip().lower()
        if env in {"local", "synthetic", "development", "dev"}:
            return True
        url = self.api_base_url.lower()
        return url.startswith(("http://localhost", "http://127.0.0.1"))

    @classmethod
    def validate(cls) -> None:
        """Fail fast if required credentials for the selected environment are missing."""
        environment = os.environ.get("SECURITY_ENVIRONMENT", "production").strip().lower()

        _require("SECURITY_API_BASE_URL")
        _require("SECURITY_TENANT_SLUG")
        _require("SECURITY_ADMIN_EMAIL")
        _require("SECURITY_ADMIN_PASSWORD")

        if environment in {"production", "staging"}:
            _require("SECURITY_SECONDARY_TENANT_SLUG")
            _require("SECURITY_SECONDARY_ADMIN_EMAIL")
            _require("SECURITY_SECONDARY_ADMIN_PASSWORD")


# Convenience module-level instance
config = SecurityConfig()
