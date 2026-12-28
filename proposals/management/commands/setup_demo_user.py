"""Backwards-compatible alias delegating to `ensure_demo_user`."""

import os

from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create or update the dedicated ScopeLock demo workspace account (alias for ensure_demo_user)."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--username", default="", help="Optional override for DEMO_USERNAME.")
        parser.add_argument("--password", default="", help="Optional override for DEMO_PASSWORD.")
        parser.add_argument(
            "--skip-if-missing-password",
            action="store_true",
            help="Skip without error when DEMO_PASSWORD is not configured.",
        )

    def handle(self, *args, **options) -> None:
        password = options["password"] or os.environ.get("DEMO_PASSWORD", "")
        if options["skip_if_missing_password"] and (not password or not password.strip()):
            self.stdout.write(
                self.style.WARNING("DEMO_PASSWORD is not set; skipping demo user provisioning.")
            )
            return

        call_command(
            "ensure_demo_user",
            username=options["username"],
            password=options["password"],
            stdout=self.stdout,
            stderr=self.stderr,
        )
