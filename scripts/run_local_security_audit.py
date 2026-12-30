#!/usr/bin/env python3
"""Run a deterministic, isolated OWASP/tenancy audit against the local API.

This script is the local counterpart to `.github/workflows/security-audit.yml`.
It does not need live target credentials: it exercises the API test suite's
security-relevant tests (tenant isolation, auth, injection, webhook signature
verification, etc.) against a fresh local database.

Usage:
    source .venv/bin/activate
    docker compose up -d postgres redis qdrant
    DATABASE_URL=postgresql+asyncpg://mtp:mtp@localhost:5432/mtp \
      QDRANT_URL=http://localhost:6333 \
      python scripts/run_local_security_audit.py

The script writes a sanitized JSON evidence file (default:
`reports/audit/local-security-audit.json`) and exits non-zero if any test
fails, so it can be used as a gate in CI or local pre-flight checks.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = ROOT / "reports" / "audit"
DEFAULT_OUTPUT = REPORTS_DIR / "local-security-audit.json"

# Deterministic API tests that cover OWASP Top 10 / tenancy / access-control
# concerns without live provider credentials.
_AUDIT_TEST_PATHS = [
    "services/api/tests/test_tenant_isolation.py",
    "services/api/tests/test_auth.py",
    "services/api/tests/test_webhooks.py",
    "services/api/tests/test_files.py",
    "services/api/tests/test_customer_portal.py",
]


def _run_pytest(test_paths: list[str]) -> dict[str, Any]:
    """Execute pytest and return a structured result."""
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        *test_paths,
        "-q",
        "--tb=short",
        # The project addopts enable coverage by default; --no-cov conflicts
        # with explicit --cov options, so override the default addopts here.
        "-o",
        "addopts=",
    ]
    result = subprocess.run(
        cmd,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    return {
        "command": " ".join(cmd),
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }


def _parse_counts(stdout: str) -> dict[str, int]:
    """Extract passed/failed/skipped/error counts from pytest summary lines."""
    counts: dict[str, int] = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
    for line in reversed(stdout.splitlines()):
        # Match pytest's final summary line, which may include warnings:
        # "6 passed, 2 failed, 1 skipped in 5.88s"
        # "102 passed, 915 warnings in 42.55s"
        # "10 passed, 1 failed, 1 error in 12.34s"
        if " in " in line and ("passed" in line or "failed" in line or "error" in line):
            parts = line.replace(",", "").split()
            for i, token in enumerate(parts):
                key = "errors" if token == "error" else token
                if key in counts and i > 0:
                    with contextlib.suppress(ValueError):
                        counts[key] = int(parts[i - 1])
            break
    return counts


def build_report(pytest_result: dict[str, Any]) -> dict[str, Any]:
    """Build the evidence report from a pytest invocation."""
    counts = _parse_counts(pytest_result["stdout"])
    return {
        "audit_type": "local_owasp_tenancy_audit",
        "generated_at": datetime.now(UTC).isoformat(),
        "repository": str(ROOT),
        "command": pytest_result["command"],
        "result": "pass" if pytest_result["returncode"] == 0 else "fail",
        "counts": counts,
        "stdout": pytest_result["stdout"],
        "stderr": pytest_result["stderr"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a deterministic local OWASP/tenancy audit.")
    parser.add_argument(
        "--output",
        default=os.getenv("LOCAL_SECURITY_AUDIT_OUTPUT", str(DEFAULT_OUTPUT)),
        help="Path to the JSON evidence file",
    )
    parser.add_argument(
        "--test-path",
        action="append",
        default=[],
        help="Additional pytest paths; repeat as needed",
    )
    args = parser.parse_args(argv)

    test_paths = list(args.test_path) if args.test_path else _AUDIT_TEST_PATHS
    pytest_result = _run_pytest(test_paths)
    report = build_report(pytest_result)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"Wrote local security audit evidence to {output_path}")

    if report["result"] == "fail":
        print(report["stdout"], file=sys.stderr)
        print(report["stderr"], file=sys.stderr)
    else:
        print(report["stdout"])

    return int(pytest_result["returncode"])


if __name__ == "__main__":
    raise SystemExit(main())
