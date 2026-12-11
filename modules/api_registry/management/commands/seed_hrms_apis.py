"""Seed the verified HRMS catalog (24 live routes + 4 Stage-4 expense routes).

Usage: python manage.py seed_hrms_apis [--environment-id UUID | --environment-name NAME] [--dry-run]
Idempotent: upserts by (environment, method, path). The 4 expense endpoints are
seeded inactive (requires_odoo_deployment) until the Odoo file is deployed.
"""
from django.core.management.base import BaseCommand, CommandError

from modules.api_registry.models import APIEndpoint
from modules.api_registry.services.hrms_catalog import HRMS_CATALOG
from modules.environments.models import OdooEnvironment


class Command(BaseCommand):
    help = "Seed HRMS API registry endpoints (verified catalog)."

    def add_arguments(self, parser):
        parser.add_argument("--environment-id", default="")
        parser.add_argument("--environment-name", default="Local Odoo")
        parser.add_argument("--dry-run", action="store_true")

    def _resolve_environment(self, options):
        if options["environment_id"]:
            try:
                return OdooEnvironment.objects.get(pk=options["environment_id"])
            except OdooEnvironment.DoesNotExist as exc:
                raise CommandError(f"Environment {options['environment_id']} not found.") from exc
        from django.conf import settings

        env, created = OdooEnvironment.objects.get_or_create(
            name=options["environment_name"],
            defaults={"base_url": settings.ODOO_SETTINGS.base_url, "env_type": "Development",
                      "odoo_version": "19", "default_auth_type": "employee_token"})
        self.stdout.write(f"Environment: {env.name} ({'created' if created else 'existing'})")
        return env

    def handle(self, *args, **options):
        environment = self._resolve_environment(options)
        created = updated = 0
        for (name, category, method, path, auth_method, body, query,
             expected_status, requires_deploy, description) in HRMS_CATALOG:
            values = {
                "name": name, "module": category, "auth_method": auth_method,
                "request_body": body, "query_params": query,
                "expected_status": expected_status, "timeout_seconds": 10.0,
                "description": description, "source": "seed",
                "requires_odoo_deployment": requires_deploy,
                "is_active": not requires_deploy,  # expense routes activate after Odoo deploy
            }
            if options["dry_run"]:
                created += 1
                continue
            existing = APIEndpoint.all_objects.filter(
                environment=environment, method=method, path=path).first()
            if existing:
                if existing.is_deleted:
                    existing.is_deleted = False
                    existing.deleted_at = None
                for key, value in values.items():
                    # preserve a human-activated flag for deploy routes once activated
                    if key == "is_active" and existing.requires_odoo_deployment and existing.is_active:
                        continue
                    setattr(existing, key, value)
                existing.save()
                updated += 1
            else:
                APIEndpoint.objects.create(environment=environment, method=method, path=path, **values)
                created += 1
        self.stdout.write(self.style.SUCCESS(
            f"{'(dry-run) ' if options['dry_run'] else ''}HRMS catalog: created={created} updated={updated} "
            f"total={len(HRMS_CATALOG)} (24 live + 4 pending Odoo deployment)"))
