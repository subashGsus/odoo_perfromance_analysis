"""Stage 4 tests: API test runner (mock transport), inactive-endpoint guard, bulk run."""
import json

import httpx
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from modules.accounts.models import Role
from modules.api_registry.models import APIEndpoint
from modules.api_testing.models import APITestCase
from modules.api_testing.services.runner import run_test_case, run_test_cases
from modules.environments.models import OdooEnvironment
from modules.odoo_connections.services.connections import create_connection
from modules.test_users.services.users import create_test_user

User = get_user_model()
STRONG = "Engineer#2026x"


def hrms_handler(request):
    path = request.url.path
    if path == "/api/v1/hrms/auth/login":
        body = json.loads(request.content.decode() or "{}")
        if body.get("employee_code") == "ANM001" and body.get("password") == "secret-pass-1":
            return httpx.Response(200, json={"status": "ok", "token": "tok-secret", "employee": {}})
        return httpx.Response(401, json={"status": "error", "message": "Invalid credentials."})
    if path == "/api/v1/hrms/leaves/balance":
        if request.headers.get("Authorization") == "Bearer tok-secret":
            return httpx.Response(200, json={"status": "ok", "balances": [{"leave_type_id": 3, "balance": 9}]})
        return httpx.Response(401, json={"status": "error", "message": "bad token"})
    return httpx.Response(404, json={})


class RunnerTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        create_connection(None, self.env, name="HRMS", auth_type="employee_token",
                          probe_username="ANM001", credential="secret-pass-1", is_default=True)
        self.endpoint = APIEndpoint.objects.create(
            environment=self.env, name="Leave Balance", module="Leave",
            path="/api/v1/hrms/leaves/balance", method="GET", auth_method="employee_token",
            source="seed")

    def test_single_run_passes_and_redacts(self):
        case = APITestCase.objects.create(name="Balance check", environment=self.env, endpoint=self.endpoint)
        result = run_test_case(None, case, transport=httpx.MockTransport(hrms_handler))
        self.assertTrue(result["ok"])
        self.assertEqual(result["status_code"], 200)
        self.assertIsNotNone(result["latency_ms"])
        self.assertNotIn("tok-secret", result["response_excerpt"])
        case.refresh_from_db()
        self.assertEqual(case.last_status_code, 200)

    def test_wrong_credential_is_auth_error(self):
        bad_user = create_test_user(None, self.env, employee_code="ANM002", password="wrong-pass-99")
        case = APITestCase.objects.create(name="Balance bad creds", environment=self.env,
                                          endpoint=self.endpoint, test_user=bad_user)
        result = run_test_case(None, case, transport=httpx.MockTransport(hrms_handler))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_kind"], "auth")

    def test_inactive_endpoint_cannot_be_bound_or_run(self):
        inactive = APIEndpoint.objects.create(
            environment=self.env, name="Draft", module="Custom", path="/api/v1/hrms/draft",
            method="GET", is_active=False, source="discovery-static")
        case = APITestCase.objects.create(name="Draft case", environment=self.env, endpoint=inactive)
        result = run_test_case(None, case, transport=httpx.MockTransport(hrms_handler))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_kind"], "config_missing")
        # API binding is rejected too
        eng = User.objects.create_user("eng", password=STRONG, role=Role.objects.get(slug="testing_engineer"))
        self.client.force_login(eng)
        resp = self.client.post(reverse("api-test-case-list"), json.dumps({
            "name": "Via API", "environment": str(self.env.pk), "endpoint": str(inactive.pk)}),
            content_type="application/json")
        self.assertEqual(resp.status_code, 400)

class BulkRunnerTransactionTests(TransactionTestCase):
    """Concurrent bulk needs committed rows visible to worker-thread connections
    (plain TestCase wraps everything in one transaction other threads cannot see)."""

    def test_bulk_run_concurrent(self):
        env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        create_connection(None, env, name="HRMS", auth_type="employee_token",
                          probe_username="ANM001", credential="secret-pass-1", is_default=True)
        endpoint = APIEndpoint.objects.create(
            environment=env, name="Leave Balance", module="Leave",
            path="/api/v1/hrms/leaves/balance", method="GET", auth_method="employee_token", source="seed")
        case1 = APITestCase.objects.create(name="Balance check 1", environment=env, endpoint=endpoint)
        case2 = APITestCase.objects.create(name="Balance check 2", environment=env, endpoint=endpoint)
        results = run_test_cases(None, [case1, case2], concurrency=2,
                                 transport=httpx.MockTransport(hrms_handler))
        self.assertEqual(len(results), 2)
        self.assertTrue(all(r["ok"] for r in results))
