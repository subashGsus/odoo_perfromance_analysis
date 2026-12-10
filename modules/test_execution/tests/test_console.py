"""Employee Test Console tests: per-employee login match, actions, HR status refresh, UI."""
import json
from unittest import mock

import httpx
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modules.accounts.models import Role
from modules.environments.models import OdooEnvironment
from modules.test_execution.models import EmployeeActionRun
from modules.test_execution.services.console import execute_run, refresh_run_statuses
from modules.test_users.services.users import create_test_user

User = get_user_model()
PASSWORDS = {"ANM001": "pass-one-12", "ANM002": "pass-two-12"}
TOKENS = {"ANM001": "tok-1", "ANM002": "tok-2"}


def web_handler(request):
    path = request.url.path
    login_html = ('<html><form><input type="hidden" name="csrf_token" value="csrf123">'
                  '<input name="login"><input name="password"></form></html>')
    if path == "/web/login" and request.method == "GET":
        return httpx.Response(200, text=login_html)
    if path == "/web/login" and request.method == "POST":
        body = request.content.decode()
        if "login=ANM001" in body and "csrf_token=csrf123" in body:
            return httpx.Response(302, headers={"Location": "/web",
                                                "Set-Cookie": "session_id=sess-mfg; Path=/"})
        return httpx.Response(200, text=login_html)
    if path.startswith("/web/dataset/call_kw/"):
        return httpx.Response(200, json={"result": [{"id": 1, "name": "MO0001"}, {"id": 2, "name": "MO0002"}]})
    return httpx.Response(404, text="")


def handler(request):
    path = request.url.path
    body = {}
    if request.content:
        try:
            body = json.loads(request.content.decode())
        except ValueError:
            body = {}
    if path == "/api/v1/hrms/auth/login":
        code = body.get("employee_code")
        if PASSWORDS.get(code) == body.get("password"):
            return httpx.Response(200, json={"status": "ok", "token": TOKENS[code],
                                             "employee": {"name": f"Name-{code}"}})
        return httpx.Response(401, json={"status": "error", "message": "Invalid credentials."})
    if path == "/api/v1/hrms/auth/me":
        if request.headers.get("Authorization") in ("Bearer tok-1", "Bearer tok-2"):
            return httpx.Response(200, json={"status": "ok", "employee": {"name": "X"}})
        return httpx.Response(401, json={"status": "error", "message": "bad token"})
    if path == "/api/v1/hrms/expense-categories":
        return httpx.Response(200, json={"status": "ok", "categories": [{"id": 100, "name": "Communication"}]})
    if path == "/api/v1/hrms/auth/logout":
        return httpx.Response(200, json={"status": "ok", "message": "Logged out."})
    if path == "/api/v1/hrms/expenses/apply":
        if request.headers.get("Authorization") not in ("Bearer tok-1", "Bearer tok-2"):
            return httpx.Response(401, json={"status": "error", "message": "Invalid or expired token."})
        return httpx.Response(200, json={"status": "ok", "id": 501, "state": "submitted", "total": 100})
    if path == "/api/v1/hrms/expenses":
        return httpx.Response(200, json={"status": "ok", "expenses": [{"id": 501, "state": "approved"}]})
    if path == "/api/v1/hrms/leaves/types":
        return httpx.Response(200, json={"status": "ok", "leave_types": [{"id": 76, "name": "Earned Leave (EL)"}]})
    if path == "/api/v1/hrms/leaves/apply":
        if request.headers.get("Authorization") not in ("Bearer tok-1", "Bearer tok-2"):
            return httpx.Response(401, json={"status": "error", "message": "Invalid or expired token."})
        return httpx.Response(200, json={"status": "ok", "id": 601, "state": "confirm"})
    if path == "/api/v1/hrms/leaves":
        return httpx.Response(200, json={"status": "ok", "leaves": [{"id": 601, "state": "validate"}]})
    if path == "/api/v1/hrms/permissions/apply":
        if request.headers.get("Authorization") not in ("Bearer tok-1", "Bearer tok-2"):
            return httpx.Response(401, json={"status": "error", "message": "Invalid or expired token."})
        return httpx.Response(200, json={"status": "ok", "id": 701, "state": "submitted"})
    if path == "/api/v1/hrms/permissions":
        return httpx.Response(200, json={"status": "ok", "permissions": [{"id": 701, "state": "approved"}]})
    if path == "/api/v1/hrms/onduty/apply":
        if request.headers.get("Authorization") not in ("Bearer tok-1", "Bearer tok-2"):
            return httpx.Response(401, json={"status": "error", "message": "Invalid or expired token."})
        return httpx.Response(200, json={"status": "ok", "id": 801, "state": "submitted"})
    if path == "/api/v1/hrms/onduty":
        return httpx.Response(200, json={"status": "ok", "onduty": [{"id": 801, "state": "approved"}]})
    return httpx.Response(404, json={})


TRANSPORT = httpx.MockTransport(handler)


class ConsoleServiceTests(TestCase):
    def setUp(self):
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        create_test_user(None, self.env, employee_code="ANM001", password="pass-one-12", name="User One")
        create_test_user(None, self.env, employee_code="ANM002", password="pass-two-12", name="User Two")
        # ANM003's stored password does not match what Odoo handler accepts -> login fail row
        create_test_user(None, self.env, employee_code="ANM003", password="wrong-stored-1", name="User Three")

    def _run(self, action, codes, **params):
        # Gate flow: apply actions require a prior Login run (session stored on user).
        if action not in ("login", "logout"):
            login_run = EmployeeActionRun.objects.create(
                environment=self.env, action="login",
                parameters={"employee_codes": codes}, status="running", started_at=timezone.now())
            execute_run(login_run.pk, transport=TRANSPORT, workers=3)
        parameters = {"employee_codes": codes, **params}
        run = EmployeeActionRun.objects.create(
            environment=self.env, action=action, parameters=parameters,
            status="running", started_at=timezone.now())
        return execute_run(run.pk, transport=TRANSPORT, workers=3)

    def test_login_action_matches_employees_in_odoo(self):
        run = self._run("login", ["ANM001", "ANM002", "ANM003"])
        self.assertEqual(run.status, "completed")
        self.assertEqual(run.login_success_count, 2)
        self.assertEqual(run.failure_count, 1)
        failed = run.results.get(employee_code="ANM003")
        self.assertFalse(failed.login_ok)
        self.assertEqual(failed.error_kind, "auth")
        ok = run.results.get(employee_code="ANM001")
        self.assertTrue(ok.login_ok)
        self.assertTrue(ok.details["matched_in_odoo"])
        self.assertEqual(ok.odoo_employee_name, "Name-ANM001")
        self.assertIsNotNone(ok.request_sent_at)
        self.assertIsNotNone(ok.response_at)

    def test_expense_action_applies_in_odoo_with_reason(self):
        run = self._run("expense", ["ANM001", "ANM002"], reason="Team lunch", amount="250")
        self.assertEqual(run.success_count, 2)
        row = run.results.get(employee_code="ANM001")
        self.assertTrue(row.action_ok)
        self.assertEqual(row.odoo_record_id, "501")
        self.assertEqual(row.odoo_state, "submitted")
        self.assertEqual(row.details["request"]["body"]["description"], "Team lunch")
        self.assertEqual(row.details["request"]["body"]["amount"], 250.0)
        self.assertEqual(row.details["fetched_category_id"], 100)

    def test_leave_fallback_when_types_endpoint_missing(self):
        """Leave-types 404 (undeployed on odoo.sh) -> fall back to balance endpoint type."""
        def handler_404_types(request):
            if request.url.path == "/api/v1/hrms/leaves/types":
                return httpx.Response(404, json={})
            if request.url.path == "/api/v1/hrms/leaves/balance":
                return httpx.Response(200, json={"status": "ok", "balances": [{"leave_type_id": 76, "balance": 5}]})
            return handler(request)

        # ANM001 must be logged in: run login gate with the fallback-aware handler's login path
        login_run = EmployeeActionRun.objects.create(
            environment=self.env, action="login", parameters={"employee_codes": ["ANM001"]},
            status="running", started_at=timezone.now())
        execute_run(login_run.pk, transport=httpx.MockTransport(handler_404_types), workers=1)
        run = EmployeeActionRun.objects.create(
            environment=self.env, action="leave",
            parameters={"employee_codes": ["ANM001"], "reason": "Family trip"},
            status="running", started_at=timezone.now())
        result = execute_run(run.pk, transport=httpx.MockTransport(handler_404_types), workers=1)
        row = result.results.get()
        self.assertTrue(row.action_ok, row.error_message)
        self.assertEqual(row.details["fallback_leave_type_id"], 76)

    def test_leave_permission_onduty_actions(self):
        leave_run = self._run("leave", ["ANM001"], reason="Family trip")
        self.assertEqual(leave_run.results.get().odoo_record_id, "601")
        perm_run = self._run("permission", ["ANM001"], reason="Bank work")
        self.assertEqual(perm_run.results.get().odoo_record_id, "701")
        od_run = self._run("onduty", ["ANM001"], reason="Site visit", destination="Plant")
        self.assertEqual(od_run.results.get().odoo_record_id, "801")
        self.assertEqual(od_run.results.get().details["request"]["body"]["destination"], "Plant")

    def test_apply_without_login_is_gated(self):
        user = self.env.test_users.get(employee_code="ANM001")
        self.assertEqual(user.session_status, "logged_out")
        run = EmployeeActionRun.objects.create(
            environment=self.env, action="expense",
            parameters={"employee_codes": ["ANM001"], "reason": "No login"},
            status="running", started_at=timezone.now())
        execute_run(run.pk, transport=TRANSPORT, workers=1)
        row = run.results.get()
        self.assertFalse(row.action_ok)
        self.assertEqual(row.error_kind, "not_logged_in")
        self.assertEqual(row.odoo_record_id, "")
        self.assertIn("not logged in yet", row.error_message.lower())

    def test_login_stores_session_and_logout_clears_it(self):
        from modules.odoo_connections.services.credentials import decrypt_credential

        self._run("login", ["ANM001"])
        user = self.env.test_users.get(employee_code="ANM001")
        user.refresh_from_db()
        self.assertEqual(user.session_status, "logged_in")
        self.assertEqual(decrypt_credential(user.session_token_encrypted), "tok-1")
        logout_run = self._run("logout", ["ANM001"])
        self.assertTrue(logout_run.results.get().action_ok)
        user.refresh_from_db()
        self.assertEqual(user.session_status, "logged_out")
        self.assertEqual(user.session_token_encrypted, "")

    def test_expired_stored_session_is_cleared_on_401(self):
        from modules.odoo_connections.services.credentials import encrypt_credential

        user = self.env.test_users.get(employee_code="ANM001")
        ciphertext, _fp = encrypt_credential("expired-tok")
        user.session_token_encrypted = ciphertext
        user.session_status = "logged_in"
        user.save(update_fields=["session_token_encrypted", "session_status"])
        run = EmployeeActionRun.objects.create(
            environment=self.env, action="expense",
            parameters={"employee_codes": ["ANM001"], "reason": "Expired token test"},
            status="running", started_at=timezone.now())
        execute_run(run.pk, transport=TRANSPORT, workers=1)
        row = run.results.get()
        self.assertFalse(row.action_ok)
        self.assertEqual(row.error_kind, "auth")
        user.refresh_from_db()
        self.assertEqual(user.session_status, "logged_out")

    def test_manufacturing_mo_read_with_employee_credentials(self):
        from modules.test_execution.services.console import MRP_READ_ACTIONS, execute_run as _exec

        run = EmployeeActionRun.objects.create(
            environment=self.env, action="manufacturing_mo",
            parameters={"employee_codes": ["ANM001"]}, status="running", started_at=timezone.now())
        result_run = _exec(run.pk, transport=httpx.MockTransport(web_handler), workers=1)
        row = result_run.results.get()
        self.assertTrue(row.action_ok, row.error_message)
        self.assertEqual(row.error_kind, "ok")
        self.assertEqual(row.details["request"]["body"]["model"], "mrp.production")
        self.assertEqual(row.details["records_count"], 2)
        self.assertIn("mrp.production", row.odoo_record_id)
        self.assertEqual(MRP_READ_ACTIONS["manufacturing_mo"]["model"], "mrp.production")

    def test_manufacturing_bom_action(self):
        run = EmployeeActionRun.objects.create(
            environment=self.env, action="manufacturing_bom",
            parameters={"employee_codes": ["ANM001"]}, status="running", started_at=timezone.now())
        result_run = execute_run(run.pk, transport=httpx.MockTransport(web_handler), workers=1)
        row = result_run.results.get()
        self.assertEqual(row.details["request"]["body"]["model"], "mrp.bom")

    def test_refresh_shows_hr_decision_from_odoo(self):
        run = self._run("expense", ["ANM001"], reason="Travel")
        row = run.results.get()
        self.assertEqual(row.odoo_state, "submitted")
        updated = refresh_run_statuses(run, transport=TRANSPORT, workers=1)
        self.assertEqual(updated, 1)
        row.refresh_from_db()
        self.assertEqual(row.odoo_state, "approved")
        self.assertIsNotNone(row.status_checked_at)


class ConsoleUiTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        self.user = create_test_user(None, self.env, employee_code="ANM001", password="pass-one-12", name="User One")
        self.engineer = User.objects.create_user(
            "eng", password="Engineer#2026x", role=Role.objects.get(slug="testing_engineer"))
        self.client.force_login(self.engineer)

    def test_executions_page_lists_recent_console_runs_with_log_link(self):
        run = EmployeeActionRun.objects.create(
            environment=self.env, action="login", status="completed", total_count=1,
            success_count=1, login_success_count=1)
        resp = self.client.get(reverse("execution-list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Employee Console Runs")
        self.assertContains(resp, reverse("console-run-detail", args=[run.pk]))

    def test_status_api_analysis_uses_total_latency_for_login_rows(self):
        run = EmployeeActionRun.objects.create(
            environment=self.env, action="login", status="completed", total_count=2,
            success_count=2, login_success_count=2)
        from modules.test_execution.models import EmployeeActionResult

        for code, ms in (("ANM001", 1000.0), ("ANM002", 3000.0)):
            EmployeeActionResult.objects.create(
                run=run, employee_code=code, login_ok=True, action_ok=True,
                latency_ms=ms, action_latency_ms=0.0)
        resp = self.client.get(reverse("api-console-run-status", args=[run.pk]))
        self.assertEqual(resp.status_code, 200)
        analysis = resp.json()["data"]["analysis"]
        self.assertEqual(analysis["avg_action_ms"], 2000.0)
        self.assertEqual(analysis["p95_ms"], 3000.0)

    def test_create_page_shows_employees_and_action_buttons(self):
        resp = self.client.get(reverse("execution-create"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Employee Test Console")
        self.assertContains(resp, "ANM001")
        self.assertContains(resp, "Login Test")
        self.assertContains(resp, "Expense")
        self.assertContains(resp, "MO List")
        self.assertContains(resp, "BOM List")

    def test_console_action_post_creates_run(self):
        with mock.patch("modules.test_execution.views.pages.create_and_launch_run") as mocked:
            mocked.return_value = EmployeeActionRun.objects.create(
                environment=self.env, action="expense", parameters={"reason": "Team lunch"})
            resp = self.client.post(reverse("console-action"), {
                "console_environment": str(self.env.pk), "console_action": "expense",
                "employee_ids": [str(self.user.pk)], "console_reason": "Team lunch",
                "console_amount": "250", "console_date": "2026-12-09",
            })
        self.assertEqual(resp.status_code, 302)
        self.assertIn("console/runs/", resp.url)
        args, _kwargs = mocked.call_args
        self.assertEqual(args[4]["reason"], "Team lunch")

    def test_console_action_requires_reason(self):
        resp = self.client.post(reverse("console-action"), {
            "console_environment": str(self.env.pk), "console_action": "expense",
            "employee_ids": [str(self.user.pk)], "console_reason": "",
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(EmployeeActionRun.objects.count(), 0)
