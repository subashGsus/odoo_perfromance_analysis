"""Seed test users.

Primary mode (real project data): import the HR file (ANM001..ANM300, each with
their OWN App Password) — path from --file or TEST_USER_FILE env.
Fallback generator: EMP-9001.. with rotating departments, password from
TEST_USER_PASSWORD env (forced with --generate). Fallback only.
"""
import csv
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from modules.environments.models import OdooEnvironment
from modules.odoo_connections.models import AuthenticationType
from modules.test_users.models import TestUserRole
from modules.test_users.services.importer import import_test_users
from modules.test_users.services.users import create_test_user

DEPARTMENTS = ["Production", "HR", "Purchase", "Sales", "Inventory", "Quality", "Maintenance", "Accounts"]


class Command(BaseCommand):
    help = "Import HR test users (ANM001..ANM300) or generate fallback EMP-9001.. users."

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=300,
                            help="Fallback generator: number of EMP-9001.. users (default 300).")
        parser.add_argument("--file", default="", help="HR CSV/Excel file to import.")
        parser.add_argument("--generate", action="store_true",
                            help="Force fallback EMP-9001.. generation instead of file import.")
        parser.add_argument("--environment-name", default="Local Odoo",
                            help="Environment name to get-or-create (default: Local Odoo).")
        parser.add_argument("--environment-id", default="", help="Existing environment UUID.")
        parser.add_argument("--dry-run", action="store_true", help="Validate/plan only.")
        parser.add_argument("--export-csv", default="",
                            help="Fallback mode: export generated code+password CSV for Odoo-side creation.")

    def _resolve_environment(self, options):
        if options["environment_id"]:
            try:
                return OdooEnvironment.objects.get(pk=options["environment_id"])
            except OdooEnvironment.DoesNotExist as exc:
                raise CommandError(f"Environment {options['environment_id']} not found.") from exc
        from django.conf import settings

        env, created = OdooEnvironment.objects.get_or_create(
            name=options["environment_name"],
            defaults={
                "base_url": settings.ODOO_SETTINGS.base_url,
                "env_type": "Development", "odoo_version": "19",
                "default_auth_type": "employee_token",
            })
        self.stdout.write(f"Environment: {env.name} <{env.base_url}> ({'created' if created else 'existing'})")
        return env

    def handle(self, *args, **options):
        environment = self._resolve_environment(options)
        file_path = options["file"] or os.environ.get("TEST_USER_FILE", "")
        use_file = (not options["generate"]) and file_path and Path(file_path).exists()

        if use_file:
            data = Path(file_path).read_bytes()
            result = import_test_users(
                None, environment, data, Path(file_path).name,
                dry_run=options["dry_run"], source_label=str(file_path))
            self.stdout.write(self.style.SUCCESS(
                f"File import {'(dry-run) ' if result['dry_run'] else ''}from {file_path}: "
                f"created={result['created']} updated={result['updated']} rows={result['total_rows']}"))
            for error in result["errors"]:
                self.stderr.write(f"  row {error['row']} code={error['code'] or '-'}: {error['message']}")
            return

        if options["dry_run"]:
            first, last = 9001, 9000 + options["count"]
            self.stdout.write(f"[dry-run] would generate EMP-{first}..EMP-{last} "
                              f"(departments rotating {DEPARTMENTS})")
            return

        password = os.environ.get("TEST_USER_PASSWORD", "")
        if not password or password == "change-me-fallback-only":
            raise CommandError(
                "TEST_USER_PASSWORD is not set in .env (required for fallback generation). "
                "Or pass --file with the HR import file.")
        export_rows = []
        created = 0
        for i in range(options["count"]):
            code = f"EMP-{9001 + i:04d}"
            department = DEPARTMENTS[i % len(DEPARTMENTS)]
            try:
                create_test_user(
                    None, environment, employee_code=code, password=password,
                    name=f"Test User {code}", department=department,
                    role=TestUserRole.EMPLOYEE, auth_type=AuthenticationType.EMPLOYEE_TOKEN,
                    source_file="seed_test_users:generate")
                created += 1
            except Exception as exc:
                self.stderr.write(f"  skip {code}: {exc}")
            export_rows.append([code, password, department])
        self.stdout.write(self.style.SUCCESS(
            f"Generated {created} fallback users EMP-9001.. in {environment.name}."))
        if options["export_csv"]:
            with open(options["export_csv"], "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(["employee_code", "app_password", "department"])
                writer.writerows(export_rows)
            self.stdout.write(self.style.WARNING(
                f"Export written to {options['export_csv']} — contains passwords; "
                "give it only to the Odoo admin who creates these employees, then delete it."))
