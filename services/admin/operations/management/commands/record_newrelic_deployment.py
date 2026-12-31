"""Django management command to record a New Relic deployment marker."""

import os

from django.core.management.base import BaseCommand
from mtp_shared.newrelic import record_deployment_marker


class Command(BaseCommand):
    """Record a New Relic deployment marker for the admin service."""

    help = "Record a New Relic deployment marker for the admin service"

    def handle(self, *args, **options) -> None:  # type: ignore[no-untyped-def]
        app_name = os.environ.get("NEW_RELIC_APP_NAME", "mytradeportal-admin")
        recorded = record_deployment_marker(app_name)
        if recorded:
            self.stdout.write(self.style.SUCCESS(f"Recorded deployment marker for {app_name}"))
        else:
            self.stdout.write(
                self.style.WARNING(
                    f"Deployment marker not recorded for {app_name} "
                    "(NEW_RELIC_API_KEY may be unset)"
                )
            )
