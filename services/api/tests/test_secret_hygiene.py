from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from mtp_shared.config import InsecureProductionConfigError, Settings

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "secret_hygiene_check.py"
SHARED_PY = REPO_ROOT / "packages" / "shared" / "py"


def _run_git(tmp_path: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True, text=True)


def _make_temp_repo_with_script(tmp_path: Path, files: dict[str, str]) -> Path:
    """Create a git repo, commit ``files``, and place a copy of the sweep script in it."""
    _run_git(tmp_path, "init")
    _run_git(tmp_path, "config", "user.email", "test@example.com")
    _run_git(tmp_path, "config", "user.name", "Test User")

    for rel_path, content in files.items():
        target = tmp_path / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        _run_git(tmp_path, "add", rel_path)

    _run_git(tmp_path, "commit", "-m", "initial")

    script_copy = tmp_path / "scripts" / "secret_hygiene_check.py"
    script_copy.parent.mkdir(parents=True, exist_ok=True)
    script_copy.write_text(SCRIPT.read_text())
    return script_copy


def test_validate_production_rejects_insecure_defaults() -> None:
    with pytest.raises(InsecureProductionConfigError):
        Settings(
            environment="production",
            auth_secret_key="dev-auth-secret-key-change-in-production",
            minio_access_key="minioadmin",
            minio_secret_key="minioadmin",
            app_role_password="mtp_app",
            allowed_origins="*",
        ).validate_production()


def test_secret_hygiene_script_requires_env_var() -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("MTP_HYGIENE")}
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        cwd=REPO_ROOT,
        env=env,
        text=True,
        capture_output=True,
    )
    assert result.returncode != 0
    assert "MTP_HYGIENE_PASSWORD" in result.stderr


def test_secret_hygiene_script_passes_with_dummy_password() -> None:
    # Generate a value that cannot be present in any tracked file, otherwise the
    # test file itself would be flagged as a violation.
    env = os.environ.copy()
    env["MTP_HYGIENE_PASSWORD"] = uuid.uuid4().hex
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        cwd=REPO_ROOT,
        env=env,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Secret-hygiene sweep passed" in result.stdout


def test_check_tree_does_not_leak_credential_on_failure(tmp_path: Path) -> None:
    """A tree violation must be reported without echoing the credential value."""
    password = "leaked_credential_value_abc123"
    script_copy = _make_temp_repo_with_script(
        tmp_path,
        {"some/file.txt": f'password = "{password}"\n'},
    )

    env = {k: v for k, v in os.environ.items() if not k.startswith("MTP_HYGIENE")}
    env["MTP_HYGIENE_PASSWORD"] = password
    env["PYTHONPATH"] = str(SHARED_PY)

    result = subprocess.run(
        [sys.executable, str(script_copy)],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
    )

    assert result.returncode != 0, result.stdout + result.stderr
    assert "Secret-hygiene violations found" in result.stdout
    assert "some/file.txt" in result.stdout
    assert password not in result.stdout
    assert password not in result.stderr


def test_check_history_parses_paths_with_spaces(tmp_path: Path) -> None:
    """Git-quoted paths with spaces must be tracked correctly through history."""
    password = "history_space_path_xyz789"
    rel_path = "web/landing/new design/app.txt"
    script_copy = _make_temp_repo_with_script(
        tmp_path,
        {rel_path: f'secret = "{password}"\n'},
    )

    env = {k: v for k, v in os.environ.items() if not k.startswith("MTP_HYGIENE")}
    env["MTP_HYGIENE_PASSWORD"] = password
    env["PYTHONPATH"] = str(SHARED_PY)

    result = subprocess.run(
        [sys.executable, str(script_copy)],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
    )

    assert result.returncode != 0, result.stdout + result.stderr
    assert "Secret-hygiene violations found" in result.stdout
    assert rel_path in result.stdout
    assert password not in result.stdout
    assert password not in result.stderr
