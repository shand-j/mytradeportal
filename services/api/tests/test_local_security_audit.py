"""Tests for scripts/run_local_security_audit.py."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.asyncio

SCRIPT_PATH = Path(__file__).resolve().parents[3] / "scripts" / "run_local_security_audit.py"


def _import_script() -> Any:
    """Import the script by exec-ing its text so it does not need a package."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("run_local_security_audit", SCRIPT_PATH)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


async def test_build_report_parses_passed_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _import_script()
    result = {
        "command": "pytest x",
        "returncode": 0,
        "stdout": "6 passed, 2 skipped in 5.88s\n",
        "stderr": "",
    }
    report = module.build_report(result)
    assert report["result"] == "pass"
    assert report["counts"] == {
        "passed": 6,
        "failed": 0,
        "skipped": 2,
        "errors": 0,
    }


async def test_build_report_parses_failed_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _import_script()
    result = {
        "command": "pytest x",
        "returncode": 1,
        "stdout": "10 passed, 1 failed, 1 error in 12.34s\n",
        "stderr": "",
    }
    report = module.build_report(result)
    assert report["result"] == "fail"
    assert report["counts"] == {
        "passed": 10,
        "failed": 1,
        "skipped": 0,
        "errors": 1,
    }


async def test_main_writes_evidence_and_returns_exit_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = _import_script()
    output = tmp_path / "audit.json"

    fake_result = {
        "command": "pytest x",
        "returncode": 0,
        "stdout": "102 passed in 42.70s\n",
        "stderr": "",
    }

    with patch.object(module, "_run_pytest", return_value=fake_result):
        exit_code = module.main(["--output", str(output)])

    assert exit_code == 0
    assert output.exists()
    report = json.loads(output.read_text())
    assert report["audit_type"] == "local_owasp_tenancy_audit"
    assert report["result"] == "pass"
    assert report["counts"]["passed"] == 102


async def test_main_returns_non_zero_on_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = _import_script()
    output = tmp_path / "audit.json"

    fake_result = {
        "command": "pytest x",
        "returncode": 1,
        "stdout": "1 failed in 1.23s\n",
        "stderr": "stderr here",
    }

    with patch.object(module, "_run_pytest", return_value=fake_result):
        exit_code = module.main(["--output", str(output)])

    assert exit_code == 1
    report = json.loads(output.read_text())
    assert report["result"] == "fail"
