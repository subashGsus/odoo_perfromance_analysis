"""Stage 8 failure/limits tests: 300-user allocation, config limits, orphan finalize with timeouts."""
import json
import tempfile
from pathlib import Path

from django.core.exceptions import ValidationError
from django.test import TestCase

from modules.api_testing.services.runner import substitute
from modules.environments.models import OdooEnvironment
from modules.load_testing.models import TestConfiguration
from modules.load_testing.services.allocation import allocate_users
from modules.load_testing.services.supervisor import finalize_orphaned_execution
from modules.test_execution.models import TestExecution
from modules.test_execution.services.executions import validate_configuration
from modules.test_scenarios.models import ScenarioStep, TestScenario
from modules.test_users.models import TestUser
from modules.user_groups.models import TestUserGroup


class ScaleAllocationTests(TestCase):
    def setUp(self):
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        users = [TestUser(environment=self.env, employee_code=f"ANM-{i:04d}",
                          credential_encrypted="x") for i in range(1, 301)]
        TestUser.objects.bulk_create(users)
        self.group = TestUserGroup.objects.create(environment=self.env, name="All 300")
        self.group.users.set(TestUser.objects.filter(environment=self.env))
        scenario = TestScenario.objects.create(name="S", environment=self.env, module="HRMS")
        ScenarioStep.objects.create(scenario=scenario, order=1, custom_path="/api/v1/hrms/auth/login",
                                    method="POST")
        self.config = TestConfiguration.objects.create(
            name="Scale", environment=self.env, scenario=scenario, user_count=300,
            spawn_rate=10, duration_seconds=60)
        self.config.user_groups.set([self.group])

    def test_allocate_300_distinct(self):
        allocated = allocate_users(self.config)
        self.assertEqual(len(allocated), 300)
        self.assertEqual(len({u.employee_code for u in allocated}), 300)

    def test_allocate_500_requires_pool(self):
        other = OdooEnvironment.objects.create(name="Other", base_url="http://other.test")
        self.config.user_count = 500
        self.config.save()
        with self.assertRaises(ValidationError):
            allocate_users(self.config)

    def test_config_limits_enforced(self):
        self.config.user_count = 501  # PLATFORM_LIMITS max_test_users=500 from .env
        with self.assertRaises(ValidationError) as ctx:
            validate_configuration(self.config)
        self.assertIn("user_count", ctx.exception.message_dict)
        self.config.user_count = 10
        self.config.duration_seconds = 999999
        with self.assertRaises(ValidationError) as ctx2:
            validate_configuration(self.config)
        self.assertIn("duration_seconds", ctx2.exception.message_dict)


class OrphanFinalizeTests(TestCase):
    def test_finalize_with_login_timeouts(self):
        env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            events = [
                {"ts": "2026-12-09T10:00:00+00:00", "step": "login", "user_code": "ANM001",
                 "method": "POST", "path_label": "/api/v1/hrms/auth/login", "module": "Auth",
                 "status": None, "latency_ms": 10000.0, "ok": False, "error_kind": "timeout"},
                {"ts": "2026-12-09T10:00:01+00:00", "step": "login", "user_code": "ANM002",
                 "method": "POST", "path_label": "/api/v1/hrms/auth/login", "module": "Auth",
                 "status": None, "latency_ms": 10000.0, "ok": False, "error_kind": "timeout"},
            ]
            (run_dir / "events.jsonl").write_text(
                "\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
            execution = TestExecution.objects.create(
                status="running", planned_users=2, run_dir=str(run_dir),
                config_snapshot={"environment_id": str(env.pk), "user_count": 2})
            summary = finalize_orphaned_execution(execution)
        self.assertEqual(summary["login_failures"], 2)
        execution.refresh_from_db()
        self.assertEqual(execution.status, "cancelled")
        kinds = set(execution.user_results.values_list("login_error_kind", flat=True))
        self.assertEqual(kinds, {"timeout"})


class PlaceholderSubstituteTests(TestCase):
    def test_substitute_all_keys(self):
        context = {"employee_code": "ANM001", "password": "secret", "date": "2026-12-09",
                   "month": 12, "year": 2026, "leave_type_id": 5, "expense_category_id": 9}
        payload = {"code": "{{employee_code}}", "when": "{{date}}", "m": "{{month}}",
                   "lt": "{{leave_type_id}}", "cat": "{{expense_category_id}}",
                   "nested": [{"pw": "{{password}}"}], "n": 42, "flag": True}
        out = substitute(payload, context)
        self.assertEqual(out["code"], "ANM001")
        self.assertEqual(out["when"], "2026-12-09")
        self.assertEqual(out["m"], "12")
        self.assertEqual(out["lt"], "5")
        self.assertEqual(out["nested"][0]["pw"], "secret")
        self.assertEqual(out["n"], 42)
        self.assertTrue(out["flag"])

    def test_missing_placeholder_left_intact(self):
        out = substitute({"x": "{{unknown_key}}"}, {"date": "2026-01-01"})
        self.assertEqual(out["x"], "{{unknown_key}}")
