"""Shared pytest fixtures for the security test suite."""

from collections.abc import Iterator

import httpx
import pytest

from security.config import config


@pytest.fixture(scope="session", autouse=True)
def _validate_config() -> None:
    config.validate()


@pytest.fixture
def api_client() -> Iterator[httpx.Client]:
    """Unauthenticated API client."""
    with httpx.Client(base_url=config.api_base_url, follow_redirects=False) as client:
        yield client


@pytest.fixture(scope="session")
def primary_auth() -> dict[str, str]:
    """Login as the primary tenant admin and return auth headers."""
    with httpx.Client(base_url=config.api_base_url, follow_redirects=False) as client:
        response = client.post(
            "/auth/login",
            json={
                "tenant_slug": config.tenant_slug,
                "email": config.admin_email,
                "password": config.admin_password,
            },
        )
        assert response.status_code == 200, f"Primary login failed: {response.text}"
        # The API returns the session as an HTTP-only cookie.
        cookies = response.headers.get("set-cookie", "")
        body = response.json()
        return {
            "Cookie": cookies.split(";")[0],
            "X-Tenant-ID": str(body["tenant_id"]),
        }


@pytest.fixture(scope="session")
def secondary_auth() -> dict[str, str] | None:
    """Login as the secondary tenant admin, if configured."""
    if not config.secondary_admin_email:
        return None
    with httpx.Client(base_url=config.api_base_url, follow_redirects=False) as client:
        response = client.post(
            "/auth/login",
            json={
                "tenant_slug": config.secondary_tenant_slug,
                "email": config.secondary_admin_email,
                "password": config.secondary_admin_password,
            },
        )
        assert response.status_code == 200, f"Secondary login failed: {response.text}"
        cookies = response.headers.get("set-cookie", "")
        body = response.json()
        return {
            "Cookie": cookies.split(";")[0],
            "X-Tenant-ID": str(body["tenant_id"]),
        }


@pytest.fixture(scope="session")
def auth_headers(primary_auth: dict[str, str]) -> dict[str, str]:
    """Convenience alias for primary tenant auth headers."""
    return primary_auth


@pytest.fixture(scope="session")
def admin_client() -> Iterator[httpx.Client | None]:
    """Unauthenticated client for the separate Django admin service.

    Yields None when no admin base URL is configured (common for local runs).
    """
    if not config.admin_base_url:
        yield None
        return
    with httpx.Client(base_url=config.admin_base_url, follow_redirects=False) as client:
        yield client


@pytest.fixture(scope="session")
def local_synthetic() -> bool:
    """Expose the local/synthetic flag to tests."""
    return config.is_local_synthetic
