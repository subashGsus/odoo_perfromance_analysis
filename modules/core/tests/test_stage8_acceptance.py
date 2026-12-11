"""Stage 8 acceptance-oriented tests: end-to-end mocked flow, role matrix, constraints."""
import io
import json
from datetime import datetime, timezone

import httpx
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from modules.accounts.models import Role
from modules.api_registry.models import APIEndpoint
from modules.api_registry.services.endpoints import create_endpoint
from modules.environments.models import OdooEnvironment
from modules.load_testing.models import TestConfiguration
from modules.load_testing.services.ingestion import MetricsIngestor
from modules.load_testing.services.manifest import build_manifest
from modules.load_testing.services.allocation import allocate_users
from modules.monitoring.services.issues import analyze_execution
from modules.odoo_connections.services.adapters import get_adapter
from modules.odoo_connections.services.connections import create_connection
from modules.reports.services.generator import generate_report
from modules.test_execution.services.executions import create_execution
from modules.test_scenarios.models import ScenarioStep, TestScenario
from modules.test_users.services.users import create_test_user

User = get_user_model()
STRONG = "Engineer#2026x"


def hrms_handler(request):
    path = request.url.path
    if path == "/api/v1/hrms/auth/login":
        body = json.loads(request.content.decode() or "{}")
        if body.get("employee_code") == "ANM001" and body.get("password") == "secret-pass-1":
            return httpx.Response(200, json={"status": "ok", "token": "tok-1", "employee": {}})
        return httpx.Response(401, json={"status": "error", "message": "bad"})
    if path == "/api/v1/hrms/auth/me":
        if request.headers.get("Authorization") == "Bearer tok-1":
            return httpx.Response(200, json={"status": "ok", "employee": {}})
        return httpx.Response(401, json={"status": "error", "message": "expired"})
    return httpx.Response(404, json={})


class EndToEndMockedFlowTests(TestCase):
    """Registry → scenario → config → execution → ingest → analyze → report (mocked Odoo)."""

    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        self.user = create_test_user(None, self.env, employee_code="ANM001", password="secret-pass-1")
        create_connection(None, self.env, name="HRMS", auth_type="employee_token",
                          probe_username="ANM001", credential="secret-pass-1", is_default=True)
        self.scenario = TestScenario.objects.create(name="E2E Flow", environment=self.env, module="HRMS")
        ScenarioStep.objects.create(scenario=self.scenario, order=1, step_name="Login",
                                    custom_path="/api/v1/hrms/auth/login", method="POST",
                                    payload_template={"employee_code": "{{employee_code}}",
                                                      "password": "{{password}}"})
        ScenarioStep.objects.create(scenario=self.scenario, order=2, step_name="Me",
                                    custom_path="/api/v1/hrms/auth/me", method="GET")
        self.endpoint = APIEndpoint.objects.create(
            environment=self.env, name="Me", module="Auth", path="/api/v1/hrms/auth/me",
            method="GET", auth_method="employee_token", source="seed")

    def test_full_flow(self):
        from modules.user_groups.services.groups import create_group

        group = create_group(None, self.env, name="E2E Group", user_ids=[self.user.pk])
        config = TestConfiguration.objects.create(
            name="E2E Pilot", environment=self.env, scenario=self.scenario, user_count=1,
            spawn_rate=1, duration_seconds=30)
        config.user_groups.set([group])

        # adapter layer really authenticates (mocked transport)
        adapter = get_adapter("employee_token", "http://odoo.test",
                              transport=httpx.MockTransport(hrms_handler))
        session = adapter.authenticate({"identifier": "ANM001", "password": "secret-pass-1"})
        ok, _ = adapter.authenticated_check(session)
        self.assertTrue(ok)

        manifest = build_manifest(config, allocate_users(config))
        self.assertEqual(manifest["users"][0]["password"], "secret-pass-1")

        execution = create_execution(None, config)
        ingestor = MetricsIngestor(execution, {("GET", "/api/v1/hrms/auth/me"): self.endpoint.pk})
        base = datetime(2026, 12, 9, 10, 0, 0, tzinfo=timezone.utc)
        for i, latency in enumerate((100.0, 200.0, 300.0)):
            ingestor.record({"ts": base.isoformat(), "step": "Me", "user_code": "ANM001",
                             "method": "GET", "path_label": "/api/v1/hrms/auth/me", "module": "Auth",
                             "status": 200, "latency_ms": latency, "ok": True, "error_kind": "ok"})
        ingestor.record({"ts": base.isoformat(), "step": "login", "user_code": "ANM001",
                         "method": "POST", "path_label": "/api/v1/hrms/auth/login", "module": "Auth",
                         "status": 200, "latency_ms": 150.0, "ok": True, "error_kind": "ok"})
        summary = ingestor.finalize()
        self.assertEqual(summary["authenticated"], 1)
        api_result = execution.api_results.get(path_label="/api/v1/hrms/auth/me")
        self.assertEqual(api_result.p95_ms, 290.0)

        analyze_execution(execution)
        self.assertEqual(execution.issues.count(), 0)  # clean run -> no issues

        report = generate_report(None, execution=execution, report_type="api_wise", format="xlsx")
        self.assertEqual(report.status, "generated")
        from pathlib import Path

        from django.conf import settings

        raw = (Path(settings.MEDIA_ROOT) / report.file_path).read_bytes()
        wb = load_workbook(io.BytesIO(raw))
        self.assertIn("API-wise", wb.sheetnames)

    def test_expired_token_check_fails_cleanly(self):
        adapter = get_adapter("employee_token", "http://odoo.test",
                              transport=httpx.MockTransport(hrms_handler))
        from modules.odoo_connections.services.adapters import AuthSession

        session = AuthSession(auth_type="employee_token", base_url="http://odoo.test",
                              identifier="ANM001", token="expired-token")
        ok, message = adapter.authenticated_check(session)
        self.assertFalse(ok)
        self.assertIn("401", message)


class RoleMatrixTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.users = {}
        for slug, username in [("super_admin", "root"), ("admin", "adm"), ("pt_manager", "mgr"),
                               ("testing_engineer", "eng"), ("report_viewer", "view")]:
            self.users[slug] = User.objects.create_user(
                username, password=STRONG, role=Role.objects.get(slug=slug))

    def test_permission_matrix(self):
        matrix = {
            # codename: set of slugs allowed
            "accounts.manage_users": {"super_admin", "admin"},
            "accounts.manage_roles": {"super_admin"},
            "environments.manage": {"super_admin", "admin", "pt_manager"},
            "executions.run": {"super_admin", "admin", "pt_manager", "testing_engineer"},
            "reports.generate": {"super_admin", "admin", "pt_manager", "testing_engineer"},
            "reports.download": {"super_admin", "admin", "pt_manager", "testing_engineer", "report_viewer"},
            "settings.manage": {"super_admin"},
        }
        for codename, allowed in matrix.items():
            for slug, user in self.users.items():
                self.assertEqual(user.has_platform_permission(codename), slug in allowed,
                                 f"{slug} vs {codename}")

    def test_engineer_and_manager_cannot_open_roles_page(self):
        for slug in ("testing_engineer", "pt_manager"):
            self.client.force_login(self.users[slug])
            resp = self.client.get(reverse("platform-role-list"))
            self.assertEqual(resp.status_code, 403, slug)
        self.client.force_login(self.users["super_admin"])
        resp = self.client.get(reverse("platform-role-list"))
        self.assertEqual(resp.status_code, 200)


class ConstraintTests(TestCase):
    def setUp(self):
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")

    def test_duplicate_test_user_code_rejected_by_service(self):
        create_test_user(None, self.env, employee_code="ANM001", password="pass-one-12")
        with self.assertRaises(ValidationError):
            create_test_user(None, self.env, employee_code="ANM001", password="pass-two-12")

    def test_duplicate_endpoint_rejected_by_service(self):
        create_endpoint(None, environment=self.env, name="Balance", module="Leave",
                        path="/api/v1/hrms/leaves/balance", method="GET")
        with self.assertRaises(ValidationError):
            create_endpoint(None, environment=self.env, name="Balance 2", module="Leave",
                            path="/api/v1/hrms/leaves/balance", method="GET")

    def test_duplicate_scenario_step_order_rejected_by_db(self):
        scenario = TestScenario.objects.create(name="S", environment=self.env)
        ScenarioStep.objects.create(scenario=scenario, order=1, custom_path="/a")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ScenarioStep.objects.create(scenario=scenario, order=1, custom_path="/b")
