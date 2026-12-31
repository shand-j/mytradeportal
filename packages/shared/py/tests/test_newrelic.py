"""Unit tests for the New Relic deployment marker hook."""

from __future__ import annotations

import http.client
import json
from http import HTTPStatus
from typing import Any
from unittest.mock import patch

from mtp_shared.newrelic import record_deployment_marker


class _MockResponse:
    def __init__(self, body: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        self._body = json.dumps(body).encode("utf-8")
        self.status = status
        self.code = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _MockResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_record_deployment_marker_no_ops_without_api_key() -> None:
    with patch.dict("os.environ", {"NEW_RELIC_API_KEY": ""}, clear=True):
        assert record_deployment_marker("mytradeportal-api") is False


def test_record_deployment_marker_sends_post_with_app_lookup() -> None:
    app_name = "mytradeportal-api"
    app_id = 12345
    revision = "abc123"

    lookup_response = {"applications": [{"id": app_id, "name": app_name}]}
    deployment_response: dict[str, Any] = {"deployment": {"id": 99}}

    calls: list[tuple[str, str, bytes | None]] = []

    def fake_urlopen(request, *args, **kwargs):  # type: ignore[no-untyped-def]
        calls.append((request.full_url, request.method or "GET", request.data))
        if "applications.json" in request.full_url:
            return _MockResponse(lookup_response)
        return _MockResponse(deployment_response, status=HTTPStatus.CREATED)

    with (
        patch.dict("os.environ", {"NEW_RELIC_API_KEY": "nr-api-key"}, clear=True),
        patch("urllib.request.urlopen", side_effect=fake_urlopen),
    ):
        assert record_deployment_marker(app_name, revision=revision) is True

    assert len(calls) == 2
    lookup_url, lookup_method, _ = calls[0]
    assert lookup_method == "GET"
    assert "filter%5Bname%5D=mytradeportal-api" in lookup_url

    deploy_url, deploy_method, deploy_body = calls[1]
    assert deploy_method == "POST"
    assert f"/applications/{app_id}/deployments.json" in deploy_url
    assert deploy_body is not None
    payload = json.loads(deploy_body.decode("utf-8"))
    assert payload["deployment"]["revision"] == revision
    assert "nr-api-key" not in str(payload)


def test_record_deployment_marker_uses_environment_revision() -> None:
    app_name = "mytradeportal-api"
    revision = "sha-from-env"

    with (
        patch.dict(
            "os.environ",
            {"NEW_RELIC_API_KEY": "nr-api-key", "RAILWAY_GIT_COMMIT_SHA": revision},
            clear=True,
        ),
        patch(
            "urllib.request.urlopen",
            side_effect=[
                _MockResponse({"applications": [{"id": 1, "name": app_name}]}),
                _MockResponse({"deployment": {"id": 1}}, status=HTTPStatus.CREATED),
            ],
        ),
    ):
        assert record_deployment_marker(app_name) is True


def test_record_deployment_marker_fail_open_on_http_error() -> None:
    import urllib.error

    app_name = "mytradeportal-api"

    def fake_urlopen(request, *args, **kwargs):  # type: ignore[no-untyped-def]
        raise urllib.error.HTTPError(
            url=request.full_url,
            code=HTTPStatus.UNAUTHORIZED,
            msg="Unauthorized",
            hdrs=http.client.HTTPMessage(),
            fp=None,
        )

    with (
        patch.dict("os.environ", {"NEW_RELIC_API_KEY": "bad-key"}, clear=True),
        patch("urllib.request.urlopen", side_effect=fake_urlopen),
    ):
        assert record_deployment_marker(app_name) is False


def test_record_deployment_marker_fail_open_when_app_not_found() -> None:
    app_name = "missing-app"

    with (
        patch.dict("os.environ", {"NEW_RELIC_API_KEY": "nr-api-key"}, clear=True),
        patch(
            "urllib.request.urlopen",
            return_value=_MockResponse({"applications": []}),
        ),
    ):
        assert record_deployment_marker(app_name) is False
