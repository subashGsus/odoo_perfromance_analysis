"""Seed the 3 preset scenarios (idempotent by name+is_preset).

Run after seed_hrms_apis so steps resolve registry endpoints; unresolved
(path, method) pairs fall back to custom_path and remain usable.
"""
from django.core.management.base import BaseCommand, CommandError

from modules.api_registry.models import APIEndpoint
from modules.environments.models import OdooEnvironment
from modules.test_scenarios.models import TestScenario
from modules.test_scenarios.services.presets import PRESETS
from modules.test_scenarios.services.scenarios import create_scenario, replace_scenario_steps


def _resolve_endpoint(environment, path, method):
    qs = APIEndpoint.objects.filter(path=path, method=method, is_deleted=False)
    found = qs.filter(environment=environment).first() if environment else None
    if found is None:
        found = qs.filter(environment__isnull=True).first()
    if found is None:
        found = qs.first()
    return found


class Command(BaseCommand):
    help = "Seed preset scenarios (HRMS daily, HRMS apply flow, Manufacturing daily)."

    def add_arguments(self, parser):
        parser.add_argument("--environment-id", default="")
        parser.add_argument("--environment-name", default="Local Odoo")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        environment = None
        if options["environment_id"]:
            try:
                environment = OdooEnvironment.objects.get(pk=options["environment_id"])
            except OdooEnvironment.DoesNotExist as exc:
                raise CommandError(f"Environment {options['environment_id']} not found.") from exc
        elif options["environment_name"]:
            environment = OdooEnvironment.objects.filter(name=options["environment_name"], is_deleted=False).first()

        for preset in PRESETS:
            steps = []
            for raw in preset["steps"]:
                step = {
                    "step_name": raw.get("step_name", ""), "method": raw.get("method", "GET"),
                    "payload_template": raw.get("payload", {}), "query_params": raw.get("query", {}),
                    "expected_status": raw.get("expected", 200),
                    "wait_seconds_after": raw.get("wait", 0), "weight": raw.get("weight", 1),
                    "enabled": True, "custom_path": "",
                }
                if raw.get("custom_path"):
                    step["custom_path"] = raw["custom_path"]
                else:
                    endpoint = _resolve_endpoint(environment, raw["path"], raw["method"])
                    if endpoint is not None:
                        step["endpoint"] = endpoint.pk
                    else:
                        step["custom_path"] = raw["path"]
                steps.append(step)

            if options["dry_run"]:
                self.stdout.write(f"[dry-run] preset '{preset['name']}': {len(steps)} steps")
                continue
            scenario = TestScenario.objects.filter(name=preset["name"], is_preset=True, is_deleted=False).first()
            if scenario is None:
                scenario = create_scenario(
                    None, name=preset["name"], environment=environment, module=preset["module"],
                    execution_type=preset["execution_type"], description=preset["description"],
                    is_preset=True, steps=steps)
                self.stdout.write(self.style.SUCCESS(f"Created preset '{preset['name']}' ({len(steps)} steps)"))
            else:
                scenario.environment = environment
                scenario.module = preset["module"]
                scenario.execution_type = preset["execution_type"]
                scenario.description = preset["description"]
                scenario.save()
                replace_scenario_steps(None, scenario, steps)
                self.stdout.write(f"Updated preset '{preset['name']}' ({len(steps)} steps)")
