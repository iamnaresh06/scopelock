"""Idempotent management command to create and verify the ScopeLock demo account.

Reads DEMO_USERNAME and DEMO_PASSWORD from the environment, validates both are
present, safely protects unrelated/privileged accounts, hashes passwords with
Django's auth APIs, verifies authentication via `authenticate()`, and never
prints credentials or database connection strings to logs.
"""

from __future__ import annotations

import os

from django.contrib.auth import authenticate, get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

DEMO_FIRST_NAME = "ScopeLock"
DEMO_LAST_NAME = "Demo"


def _is_dedicated_demo_account(user) -> bool:
    """Return True only when an existing user row can safely be treated as the demo account."""
    if user.is_superuser or user.is_staff:
        return False
    if user.email and (user.first_name, user.last_name) != (DEMO_FIRST_NAME, DEMO_LAST_NAME):
        return False
    return True


class Command(BaseCommand):
    help = "Ensure the dedicated ScopeLock demo workspace user exists, is active, and authenticates."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--username",
            default="",
            help="Optional override for DEMO_USERNAME.",
        )
        parser.add_argument(
            "--password",
            default="",
            help="Optional override for DEMO_PASSWORD (never logged).",
        )

    def handle(self, *args, **options) -> None:
        username = (options["username"] or os.environ.get("DEMO_USERNAME", "")).strip()
        password = options["password"] if options["password"] else os.environ.get("DEMO_PASSWORD", "")

        if not username:
            raise CommandError(
                "DEMO_USERNAME is not set. Configure DEMO_USERNAME in your environment variables."
            )
        if not password or not password.strip():
            raise CommandError(
                "DEMO_PASSWORD is not set. Configure DEMO_PASSWORD in your environment variables."
            )

        engine = connection.settings_dict.get("ENGINE", "").rsplit(".", 1)[-1] or "unknown"
        self.stdout.write(f"Database engine: {engine}")

        user_model = get_user_model()
        existing = user_model.objects.filter(username=username).first()

        if existing is None:
            user = user_model.objects.create_user(
                username=username,
                password=password,
                email="",
                first_name=DEMO_FIRST_NAME,
                last_name=DEMO_LAST_NAME,
                is_staff=False,
                is_superuser=False,
                is_active=True,
            )
            self.stdout.write(self.style.SUCCESS("Demo account created successfully."))
        else:
            if not _is_dedicated_demo_account(existing):
                raise CommandError(
                    "Refusing to modify an existing privileged or unrelated user account."
                )

            changed_fields: list[str] = []
            if not existing.check_password(password):
                existing.set_password(password)
                changed_fields.append("password")
            if not existing.is_active:
                existing.is_active = True
                changed_fields.append("is_active")
            if not existing.first_name and not existing.last_name:
                existing.first_name = DEMO_FIRST_NAME
                existing.last_name = DEMO_LAST_NAME
                changed_fields.extend(["first_name", "last_name"])

            if changed_fields:
                existing.save(update_fields=changed_fields)
                if "password" in changed_fields:
                    self.stdout.write(self.style.SUCCESS("Demo account updated successfully."))
                else:
                    self.stdout.write(self.style.SUCCESS("Demo account reactivated successfully."))
            else:
                self.stdout.write("Demo account already exists.")
            user = existing

        verified = authenticate(request=None, username=username, password=password)
        if verified is None or verified.pk != user.pk:
            raise CommandError("Demo account authentication verification failed.")

        self.stdout.write(self.style.SUCCESS("Demo account authentication verified successfully."))
