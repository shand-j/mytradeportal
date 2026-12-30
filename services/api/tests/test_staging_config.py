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
