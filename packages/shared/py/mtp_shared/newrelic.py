"""New Relic helpers shared across Python services.

Provides a fail-open deployment marker hook that records deployments via the
classic New Relic REST API when ``NEW_RELIC_API_KEY`` is configured. No
provider credentials are required at rest; the hook no-ops when the key is
absent.
"""

import json
import logging
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, cast

logger = logging.getLogger(__name__)

_DEFAULT_API_BASE_URL = "https://api.newrelic.com"


def _https_context() -> ssl.SSLContext:
    """Return a default HTTPS context.

    Python 3.12+ warns about unverified contexts; this keeps the helper safe
    without disabling certificate validation.
    """
    return ssl.create_default_context()


def _http_json_request(
    url: str,
    api_key: str,
    method: str = "GET",
    data: dict[str, Any] | None = None,
    timeout_seconds: int = 10,
) -> dict[str, Any]:
    """Make an HTTPS JSON request and return the parsed response body."""
    headers = {
        "X-Api-Key": api_key,
        "Accept": "application/json",
    }
    body: bytes | None = None
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode("utf-8")

    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(
        request, context=_https_context(), timeout=timeout_seconds
    ) as response:
        response_body = response.read()
        if not response_body:
            return {}
        return cast("dict[str, Any]", json.loads(response_body.decode("utf-8")))


def _find_application_id(
    api_base_url: str, api_key: str, app_name: str, timeout_seconds: int
) -> int:
    """Look up the numeric New Relic application ID by exact name."""
    query = urllib.parse.urlencode({"filter[name]": app_name})
    url = f"{api_base_url}/v2/applications.json?{query}"
    response = _http_json_request(url, api_key, timeout_seconds=timeout_seconds)
    applications = response.get("applications", [])
    for application in applications:
        if application.get("name") == app_name:
            app_id = application.get("id")
            if isinstance(app_id, int):
                return app_id
    raise RuntimeError(f"Application {app_name!r} not found in New Relic account")


def record_deployment_marker(
    app_name: str,
    revision: str = "",
    changelog: str = "",
    user: str = "",
    api_key: str = "",
    api_base_url: str = "",
    timeout_seconds: int = 10,
) -> bool:
    """Record a New Relic deployment marker for ``app_name``.

    The API key is read from the ``api_key`` argument, then the
    ``NEW_RELIC_API_KEY`` environment variable. If neither is set, the hook
    no-ops and returns ``False`` without raising. The API base URL defaults to
    ``https://api.newrelic.com``; EU accounts can override it with
    ``NEW_RELIC_API_BASE_URL`` or the ``api_base_url`` argument.

    ``revision`` should be a git SHA or release tag. When empty it defaults to
    ``RAILWAY_GIT_COMMIT_SHA`` / ``GIT_COMMIT`` / ``"unknown"``.
    """
    key = api_key or os.environ.get("NEW_RELIC_API_KEY", "")
    if not key:
        logger.debug("newrelic_deployment_skipped_no_key", extra={"app_name": app_name})
        return False

    base_url = api_base_url or os.environ.get("NEW_RELIC_API_BASE_URL", _DEFAULT_API_BASE_URL)
    base_url = base_url.rstrip("/")

    if not revision:
        revision = os.environ.get("RAILWAY_GIT_COMMIT_SHA") or os.environ.get(
            "GIT_COMMIT", "unknown"
        )

    try:
        app_id = _find_application_id(base_url, key, app_name, timeout_seconds)
        url = f"{base_url}/v2/applications/{app_id}/deployments.json"
        payload = {
            "deployment": {
                "revision": revision,
                "changelog": changelog,
                "description": changelog,
                "user": user,
            }
        }
        _http_json_request(url, key, method="POST", data=payload, timeout_seconds=timeout_seconds)
    except urllib.error.HTTPError as exc:
        logger.warning(
            "newrelic_deployment_http_error",
            extra={
                "app_name": app_name,
                "revision": revision,
                "status": exc.code,
            },
        )
        return False
    except Exception:
        logger.exception(
            "newrelic_deployment_failed",
            extra={"app_name": app_name, "revision": revision},
        )
        return False

    logger.info(
        "newrelic_deployment_recorded",
        extra={"app_name": app_name, "revision": revision},
    )
    return True
