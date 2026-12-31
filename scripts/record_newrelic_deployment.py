#!/usr/bin/env python3
"""CLI to record a New Relic deployment marker for any service.

Reads ``NEW_RELIC_API_KEY`` from the environment. The app name defaults to
``NEW_RELIC_APP_NAME`` and falls back to a service-specific default.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packages" / "shared" / "py"))

from mtp_shared.newrelic import record_deployment_marker  # noqa: E402

_SERVICE_DEFAULTS: dict[str, str] = {
    "api": "mytradeportal-api",
    "admin": "mytradeportal-admin",
    "data-pipeline": "mytradeportal-data-pipeline",
}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Record a New Relic deployment marker for a service."
    )
    parser.add_argument(
        "--service",
        choices=list(_SERVICE_DEFAULTS.keys()),
        help="Service short name (used for the default app name)",
    )
    parser.add_argument("--app-name", help="Override the New Relic application name")
    parser.add_argument("--revision", default="", help="Git SHA or release tag")
    parser.add_argument("--changelog", default="", help="Deployment changelog")
    parser.add_argument("--user", default="", help="User/actor who deployed")
    args = parser.parse_args()

    app_name = args.app_name or os.environ.get(
        "NEW_RELIC_APP_NAME",
        _SERVICE_DEFAULTS.get(args.service, "mytradeportal"),
    )

    if not os.environ.get("NEW_RELIC_API_KEY"):
        print(
            f"[record_newrelic_deployment] NEW_RELIC_API_KEY not set; "
            f"skipping deployment marker for {app_name}."
        )
        return 0
    recorded = record_deployment_marker(
        app_name=app_name,
        revision=args.revision,
        changelog=args.changelog,
        user=args.user,
    )
    return 0 if recorded else 1


if __name__ == "__main__":
    raise SystemExit(main())
