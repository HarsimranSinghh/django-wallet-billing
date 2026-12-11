from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from users.models import User


class Command(BaseCommand):
    help = "Create a provider account using an interactive password prompt."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, **options):
        user = User(
            username=User.normalize_username(options["username"]),
            role=User.Role.PROVIDER,
        )
        password = getpass("Password: ")
        if password != getpass("Confirm password: "):
            raise CommandError("Passwords differ.")
        try:
            user.full_clean(exclude=["password"])
            validate_password(password, user)
            user.set_password(password)
            user.save(force_insert=True)
        except (ValidationError, IntegrityError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            self.style.SUCCESS(f"Created provider {user.username} (ID {user.pk}).")
        )
