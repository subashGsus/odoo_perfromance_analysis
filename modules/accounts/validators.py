"""Platform password complexity rule (min length enforced by Django's
MinimumLengthValidator=10; this adds character-class requirements)."""
import re

from django.core.exceptions import ValidationError


class PlatformPasswordValidator:
    SPECIAL = set("!@#$%^&*()_+-=[]{};:,.<>?/")

    def validate(self, password, user=None):
        checks = {
            "uppercase letter": any(c.isupper() for c in password),
            "lowercase letter": any(c.islower() for c in password),
            "digit": any(c.isdigit() for c in password),
            "special character": any(c in self.SPECIAL for c in password),
        }
        missing = [label for label, ok in checks.items() if not ok]
        if missing:
            raise ValidationError(
                "Password must contain at least one: " + ", ".join(missing) + ".",
                code="password_complexity",
            )

    def get_help_text(self):
        return "Must include uppercase, lowercase, a digit and a special character (min 10 chars)."
