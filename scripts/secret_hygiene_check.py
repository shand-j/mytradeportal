#!/usr/bin/env python3
"""Reproducible secret-hygiene sweep for the local demo credential.

Run with the credential value in the ``MTP_HYGIENE_PASSWORD`` environment
variable. The value is never printed, logged, or placed in subprocess command
arguments; it is passed to git through a temporary pattern file.

Checks:
1. The credential only appears in the known local-only files:
   ``scripts/seed_demo_estate.py``, ``scripts/capture-screenshots.mjs``,
   ``docs/testing-accounts.md`` and ``docs/test-report.md``.
2. Git history has never introduced the credential into any other tracked file.
3. ``Settings.validate_production()`` rejects insecure defaults.

This script is safe to run in CI: it only inspects the working tree and git
history; it never touches production credentials.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ALLOWED_PATHS = {
    "scripts/seed_demo_estate.py",
    "scripts/capture-screenshots.mjs",
    "docs/testing-accounts.md",
    "docs/test-report.md",
}
ENV_VAR = "MTP_HYGIENE_PASSWORD"


def _get_password() -> str:
    password = os.environ.get(ENV_VAR, "").strip()
    if not password:
        raise SystemExit(f"{ENV_VAR} environment variable is required")
    return password


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


def _pattern_file(password: str) -> Path:
    fd, path = tempfile.mkstemp(prefix="mtp-hygiene-", suffix=".txt")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(password)
    except Exception:
        os.unlink(path)
        raise
    return Path(path)


def check_tree(password: str) -> list[str]:
    """Return violations where the credential appears outside allowed files."""
    pattern_file = _pattern_file(password)
    try:
        result = _run(["git", "grep", "-n", "-f", str(pattern_file), "--"])
    finally:
        pattern_file.unlink(missing_ok=True)

    # git grep returns 1 when no matches are found; any other non-zero exit is
    # a real error and must fail closed.
    if result.returncode == 1 and not result.stdout:
        return []
    if result.returncode != 0:
        return [f"git grep failed (exit {result.returncode}): {result.stderr.strip()}"]

    violations: list[str] = []
    for line in result.stdout.splitlines():
        # git grep -n output is "path:line_number:matched_content".
        # Record only the location, never the matched content, so a failure
        # cannot leak the credential back into CI logs.
        path, _sep, rest = line.partition(":")
        line_no, _sep, _content = rest.partition(":")
        if path not in ALLOWED_PATHS:
            violations.append(f"{path}:{line_no}")
    return violations


def check_history(password: str) -> list[str]:
    """Return tracked files (outside the allow-list) that added the credential."""
    # We stream `git log --all -p` and inspect `+` lines ourselves so the
    # credential never appears in any subprocess argument.
    process = subprocess.Popen(
        ["git", "log", "--all", "-p"],
        cwd=REPO_ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    violations: set[str] = set()
    current_file = ""
    try:
        assert process.stdout is not None
        for line in process.stdout:
            if line.startswith("diff --git "):
                # Git quotes paths that contain spaces or special characters, e.g.
                #   diff --git "a/old name" "b/new name"
                # Split on the rightmost " b/" separator to obtain the new path,
                # then strip the surrounding quotes, unescape \" -> ", and drop
                # the trailing newline carried by stdout iteration.
                remainder = line[len("diff --git ") :].rstrip("\n")
                _a_path, _sep, b_path = remainder.rpartition(" b/")
                current_file = b_path.strip('"').replace('\\"', '"')
                continue
            # Added content lines start with '+' but not '+++' (the new file
            # header). Context/removal lines and hunk headers are ignored.
            if (
                line.startswith("+")
                and not line.startswith("+++")
                and password in line[1:]
                and current_file
                and current_file not in ALLOWED_PATHS
            ):
                violations.add(current_file)
    finally:
        if process.stdout is not None:
            process.stdout.close()

    returncode = process.wait()
    if returncode != 0:
        stderr = process.stderr.read() if process.stderr else ""
        return [f"git log failed (exit {returncode}): {stderr.strip()}"]
    return sorted(violations)


def check_validate_production() -> list[str]:
    """Confirm the production boot-guard rejects insecure defaults."""
    try:
        from mtp_shared.config import InsecureProductionConfigError, Settings
    except Exception as exc:
        return [f"could not import Settings: {exc}"]

    try:
        Settings(
            environment="production",
            auth_secret_key="dev-auth-secret-key-change-in-production",
            minio_access_key="minioadmin",
            minio_secret_key="minioadmin",
            app_role_password="mtp_app",
            allowed_origins="*",
        ).validate_production()
        return ["validate_production() did not reject insecure defaults"]
    except InsecureProductionConfigError:
        return []
    except Exception as exc:
        return [f"validate_production() raised unexpected {type(exc).__name__}: {exc}"]


def main() -> int:
    password = _get_password()
    violations = check_tree(password) + check_history(password) + check_validate_production()
    if violations:
        print("Secret-hygiene violations found:")
        for violation in violations:
            print(f"  - {violation}")
        return 1
    print("Secret-hygiene sweep passed.")
    print(f"  - Credential contained to {len(ALLOWED_PATHS)} local-only files.")
    print("  - No unexpected historical introductions found.")
    print("  - Settings.validate_production() rejects insecure defaults.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
