"""Non-interactive command to create or update the ScopeLock evaluator demo user."""

import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create or update the dedicated ScopeLock demo workspace account from environment variables."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--username",
            default="",
            help="Demo username (defaults to DEMO_USERNAME env var or 'demo').",
        )
        parser.add_argument(
            "--password",
            default="",
            help="Demo password (defaults to DEMO_PASSWORD env var; never printed to logs).",
        )
        parser.add_argument(
            "--skip-if-missing-password",
            action="store_true",
            help="Exit cleanly with a warning if DEMO_PASSWORD is not configured (useful during initial builds).",
        )

    def handle(self, *args, **options) -> None:
        username = (options["username"] or settings.DEMO_USERNAME or "demo").strip()
        password = options["password"] or os.environ.get("DEMO_PASSWORD", "")

        if not username:
            raise CommandError("Demo username cannot be empty.")

        if not password:
            if options["skip_if_missing_password"]:
                self.stdout.write(
                    self.style.WARNING(
                        f"DEMO_PASSWORD is not set; skipping demo user provisioning for '{username}'."
                    )
                )
                return
            raise CommandError(
                "DEMO_PASSWORD is not set. Set DEMO_PASSWORD in your environment or pass --password."
            )

        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(
            username=username,
            defaults={
                "first_name": "ScopeLock",
                "last_name": "Demo",
                "email": "",
                "is_staff": False,
                "is_superuser": False,
            },
        )
        user.set_password(password)
        user.is_active = True
        user.save()

        action = "Created" if created else "Updated"
        self.stdout.write(self.style.SUCCESS(f"{action} demo workspace user '{username}'."))
