"""IaC + Dockerfile tests for New Relic service naming and config (#26)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def _parse_iac_service_envs() -> dict[str, dict[str, bool]]:
    """Return {service_name: {var_name: is_preserve}} from .railway/railway.ts."""
    iac = (ROOT / ".railway" / "railway.ts").read_text()
    services: dict[str, dict[str, bool]] = {}
    for svc_match in re.finditer(r"const\s+(\w+)\s+=\s+service\(", iac):
        svc_name = svc_match.group(1)
        start = svc_match.end()
        env_start = iac.find("env: {", start)
        if env_start == -1:
            continue
        brace_start = env_start + len("env: {")
        depth = 1
        i = brace_start
        while i < len(iac) and depth > 0:
            if iac[i] == "{":
                depth += 1
            elif iac[i] == "}":
                depth -= 1
            i += 1
        env_block = iac[brace_start : i - 1]
        vars: dict[str, bool] = {}
        for line in env_block.splitlines():
            key_match = re.match(r"^\s*([A-Z_][A-Z0-9_]*):", line)
            if not key_match:
                continue
            key = key_match.group(1)
            vars[key] = "preserve()" in line
        services[svc_name] = vars
    return services


def test_iac_new_relic_service_names_are_distinct() -> None:
    """Each backend service reports a distinct, stable New Relic app name."""
    services = _parse_iac_service_envs()
    expected = {
        "api": "mytradeportal-api",
        "admin": "mytradeportal-admin",
        "dataPipeline": "mytradeportal-data-pipeline",
    }
    for svc_name, app_name in expected.items():
        assert services[svc_name]["NEW_RELIC_APP_NAME"] is False  # hardcoded, not preserve()
        assert f'NEW_RELIC_APP_NAME: "{app_name}"' in (ROOT / ".railway" / "railway.ts").read_text()

    names = {expected[svc] for svc in expected}
    assert len(names) == len(expected), "New Relic app names must be distinct"


def test_dockerfiles_set_new_relic_config_file() -> None:
    """Each service image points the agent at its own newrelic.ini."""
    expected = {
        # api copies services/api -> /app/services/api, so the config stays there.
        "services/api/Dockerfile": "/app/services/api/newrelic.ini",
        # admin and data-pipeline copy service contents to /app directly.
        "services/admin/Dockerfile": "/app/newrelic.ini",
        "services/data-pipeline/Dockerfile": "/app/newrelic.ini",
    }
    for path, config_file in expected.items():
        dockerfile = (ROOT / path).read_text()
        assert f"NEW_RELIC_CONFIG_FILE={config_file}" in dockerfile
