import re
import runpy
from pathlib import Path
from typing import TypedDict, cast

import pytest
from mtp_shared.config import InsecureProductionConfigError, Settings

ROOT = Path(__file__).resolve().parents[3]


class StagingConfig(TypedDict):
    api: dict[str, str]
    landing: dict[str, str]


def _load_staging_config() -> StagingConfig:
    namespace = runpy.run_path(str(ROOT / "scripts" / "ci" / "configure_staging.py"))
    return {
        "api": cast("dict[str, str]", namespace["STAGING_API_VARIABLES"]),
        "landing": cast("dict[str, str]", namespace["STAGING_LANDING_VARIABLES"]),
    }


def test_staging_mirror_uses_sandbox_and_safe_llm_caps() -> None:
    config = _load_staging_config()
    api = config["api"]

    assert api["ENVIRONMENT"] == "staging"
    assert api["PADDLE_SANDBOX"] == "true"
    assert api["LLM_PROVIDER_MODE"] == "staging_double"
    assert api["LLM_MODEL"] == "openai/kimi-k2.6"
    assert api["LLM_MAX_RETRIES"] == "1"
    assert api["AI_BURST_LIMIT_PER_HOUR"] == "10"


def test_staging_mirror_enables_worker_and_rollup_schedules() -> None:
    api = _load_staging_config()["api"]

    assert api["REMINDER_SCHEDULER_ENABLED"] == "true"
    assert api["REMINDER_TICK_SECONDS"] == "300"
    assert api["ROLLUP_SCHEDULER_ENABLED"] == "true"
    assert api["ROLLUP_TICK_SECONDS"] == "60"
    assert api["SEED_DEMO_ESTATE"] == "true"
    assert api["RATE_LIMIT_ENABLED"] == "false"


def test_staging_landing_forces_paddle_sandbox() -> None:
    landing = _load_staging_config()["landing"]

    assert landing["VITE_PADDLE_ENV"] == "sandbox"


def test_production_rejects_deterministic_llm_provider() -> None:
    settings = Settings(environment="production", llm_provider_mode="staging_double")

    with pytest.raises(InsecureProductionConfigError, match="llm_provider_mode"):
        settings.validate_production()


def test_staging_workflow_and_iac_preserve_mailpit() -> None:
    workflow = (ROOT / ".github" / "workflows" / "staging-e2e.yml").read_text()
    iac = (ROOT / ".railway" / "railway.ts").read_text()

    assert workflow.count("Route staging email to Mailpit") == 2
    assert workflow.count("python3 scripts/ci/route_env_email.py") == 2
    assert 'service("mailpit"' in iac
    assert 'image("axllent/mailpit:latest")' in iac


def test_iac_pins_rustfs_and_preserves_persistent_volume_path() -> None:
    iac = (ROOT / ".railway" / "railway.ts").read_text()
    dockerfile = (ROOT / "docker" / "rustfs" / "Dockerfile").read_text()
    entrypoint = (ROOT / "docker" / "rustfs" / "entrypoint.sh").read_text()

    assert 'dockerfilePath: "docker/rustfs/Dockerfile"' in iac
    assert 'RUSTFS_VOLUMES: "/mnt/data"' in iac
    assert "/mnt/data/rustfs" not in iac
    assert "rustfs/rustfs:1.0.6@sha256:" in dockerfile
    assert "chown 10001:10001 /mnt/data" in entrypoint
    assert "su -m -s /bin/sh rustfs -c '/etc/rustfs/entrypoint.sh'" in entrypoint
    assert not (ROOT / ".railway" / ".railway" / "railway.ts").exists()


# ---------------------------------------------------------------------------
# Railway IaC env-var source-of-truth guards (#637)
# ---------------------------------------------------------------------------

# Variables that are set in the Railway UI and must never be overwritten or
# deleted by an IaC apply. Every declaration here must use preserve().
_UI_MANAGED_VARS: dict[str, set[str]] = {
    "api": {
        "MINIO_ACCESS_KEY",
        "MINIO_SECRET_KEY",
        "OPENAI_API_KEY",
        "LLM_API_BASE",
        "LLM_API_KEY",
        "LLM_VISION_API_BASE",
        "LLM_VISION_API_KEY",
        "LLM_VISION_PROCESSING_REGION",
        "LLM_VISION_MODEL",
        "RESEND_API_KEY",
        "RESEND_FROM_EMAIL",
        "RESEND_NO_REPLY_EMAIL",
        "RESEND_WEBHOOK_SECRET",
        "SMSWORKS_API_TOKEN",
        "SMSWORKS_FROM_NUMBER",
        "SMSWORKS_WEBHOOK_USERNAME",
        "SMSWORKS_WEBHOOK_PASSWORD",
        "METABASE_DB_PASSWORD",
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
        "APP_PUBLIC_URL",
        "APP_STORE_ROOT_CA_PEM",
        "APP_STORE_NOTIFICATION_PUBLIC_KEY",
        "APP_STORE_PRODUCT_PLAN_MAP",
        "AUTH_SECRET_KEY",
        "SETUP_TOKEN",
        "RAILWAY_TOKEN",
        "PADDLE_API_KEY",
        "PADDLE_WEBHOOK_SECRET",
        "PADDLE_CLIENT_TOKEN",
        "PADDLE_PRICE_ID_STARTER",
        "PADDLE_PRICE_ID_PRO",
        "PADDLE_PRICE_ID_BUSINESS",
        "PADDLE_PRICE_ID_SOLE_TRADER_MONTH",
        "PADDLE_PRICE_ID_SOLE_TRADER_YEAR",
        "PADDLE_PRICE_ID_PRO_MONTH",
        "PADDLE_PRICE_ID_PRO_YEAR",
        "PADDLE_PRICE_ID_TEAM_MONTH",
        "PADDLE_PRICE_ID_TEAM_YEAR",
        "PADDLE_PRICE_ID_AI_OVERAGE",
        "PADDLE_PRICE_ID_AI_OVERAGE_100",
        "PADDLE_PRODUCT_ID_AI_OVERAGE",
        "AI_OVERAGE_BILLING_ENABLED",
        "AI_OVERAGE_BLOCK_250_GBP",
        "AI_OVERAGE_BLOCK_100_GBP",
        "AI_OVERAGE_MONTHLY_CAP_GBP",
        "AI_OVERAGE_WARNING_ENABLED",
        "STRIPE_SECRET_KEY",
        "STRIPE_PLATFORM_WEBHOOK_SECRET",
        "STRIPE_WEBHOOK_SECRET",
        "STRIPE_CONNECT_WEBHOOK_SECRET",
        "STRIPE_CONNECT_CLIENT_ID",
        "XERO_CLIENT_ID",
        "XERO_CLIENT_SECRET",
        "XERO_WEBHOOK_KEY",
        "ACCOUNTING_TOKEN_ENCRYPTION_KEY",
        "QUICKBOOKS_CLIENT_ID",
        "QUICKBOOKS_CLIENT_SECRET",
        "STRIPE_PUBLISHABLE_KEY",
        "PORTAL_MAGIC_TTL_DAYS",
        "INTAKE_TRIAGE_MODEL",
        "INTAKE_TRIAGE_TIMEOUT_SECONDS",
        "GUEST_THREAD_TTL_MINUTES",
        "NEW_RELIC_LICENSE_KEY",
        "APP_ROLE_PASSWORD",
    },
    "landing": {
        "VITE_PADDLE_CLIENT_TOKEN",
        "VITE_STRIPE_PUBLISHABLE_KEY",
        "VITE_PADDLE_PRICE_STARTER_MONTH",
        "VITE_PADDLE_PRICE_PRO_MONTH",
        "VITE_PADDLE_PRICE_BUSINESS_MONTH",
        "VITE_PADDLE_PRICE_SOLE_TRADER_MONTH",
        "VITE_PADDLE_PRICE_SOLE_TRADER_YEAR",
        "VITE_PADDLE_PRICE_PRO_YEAR",
        "VITE_PADDLE_PRICE_TEAM_MONTH",
        "VITE_PADDLE_PRICE_TEAM_YEAR",
    },
    "admin": {
        "SECRET_KEY",
        "DJANGO_SUPERUSER_USERNAME",
        "DJANGO_SUPERUSER_EMAIL",
        "DJANGO_SUPERUSER_PASSWORD",
        "NEW_RELIC_LICENSE_KEY",
        "APP_ROLE_PASSWORD",
    },
    "dataPipeline": {
        "OPENAI_API_KEY",
        "APIFY_API_TOKEN",
        "NEW_RELIC_LICENSE_KEY",
        "APP_ROLE_PASSWORD",
    },
}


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


def test_iac_has_no_duplicate_env_var_declarations() -> None:
    """Duplicate keys in a service env block cause the last value to win silently."""
    services = _parse_iac_service_envs()
    duplicates: dict[str, list[str]] = {}
    for svc_name, vars in services.items():
        seen: set[str] = set()
        dups: list[str] = []
        for key in vars:
            if key in seen:
                dups.append(key)
            seen.add(key)
        if dups:
            duplicates[svc_name] = dups
    assert not duplicates, f"Duplicate env var declarations found: {duplicates}"


def test_iac_preserves_ui_managed_variables() -> None:
    """UI-managed vars (secrets, Paddle price IDs, OVH vision, Xero, etc.) must use preserve()."""
    services = _parse_iac_service_envs()
    violations: list[str] = []
    for svc_name, expected_vars in _UI_MANAGED_VARS.items():
        svc_vars = services.get(svc_name, {})
        for var in expected_vars:
            if var not in svc_vars:
                continue
            if not svc_vars[var]:
                violations.append(f"{svc_name}.{var}")
    assert not violations, f"UI-managed vars not using preserve(): {violations}"


def test_iac_paddle_env_is_environment_aware() -> None:
    """PADDLE_SANDBOX/VITE_PADDLE_ENV derive from RAILWAY_ENVIRONMENT (#638)."""
    iac = (ROOT / ".railway" / "railway.ts").read_text()

    assert (
        'const PADDLE_ENV = process.env.RAILWAY_ENVIRONMENT === "production" ? "production" : "sandbox"'
        in iac
    )
    assert (
        'const PADDLE_SANDBOX_FLAG = process.env.RAILWAY_ENVIRONMENT === "production" ? "false" : "true"'
        in iac
    )
    assert "PADDLE_SANDBOX: PADDLE_SANDBOX_FLAG" in iac
    assert "VITE_PADDLE_ENV: PADDLE_ENV" in iac
