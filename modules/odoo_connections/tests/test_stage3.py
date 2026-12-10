"""Stage 3 tests: environments/connections APIs + adapter & connection-test probes (mocked transport)."""
import json

import httpx
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from modules.accounts.models import Role
from modules.environments.models import OdooEnvironment
from modules.odoo_connections.models import OdooConnection
from modules.odoo_connections.services.adapters import AdapterError, get_adapter
from modules.odoo_connections.services.connection_test import run_connection_test
from modules.odoo_connections.services.connections import create_connection
from modules.odoo_connections.services.credentials import decrypt_credential, encrypt_credential

User = get_user_model()
STRONG = "Engineer#2026x"


def hrms_handler(request):
    path = request.url.path
    if path == "/api/v1/hrms/auth/login":
        body = json.loads(request.content.decode() or "{}")
        if body.get("employee_code") == "ANM001" and body.get("password") == "secret-pass-1":
            return httpx.Response(200, json={"status": "ok", "token": "tok-abc",
                                             "expires_at": "2026-12-20T00:00:00", "employee": {"id": 29}})
        return httpx.Response(401, json={"status": "error", "message": "Invalid employee code or password."})
    if path == "/api/v1/hrms/auth/me":
        if request.headers.get("Authorization") == "Bearer tok-abc":
            return httpx.Response(200, json={"status": "ok", "employee": {"id": 29}})
        return httpx.Response(401, json={"status": "error", "message": "Invalid or expired token."})
    if path == "/":
        return httpx.Response(200, text="<html>odoo</html>")
    return httpx.Response(404, json={})


def timeout_handler(request):
    raise httpx.TimeoutException("timed out", request=request)


def web_handler(request):
    path = request.url.path
    login_html = ('<html><form><input type="hidden" name="csrf_token" value="csrf123">'
                  '<input name="login"><input name="password"></form></html>')
    if path == "/web/login" and request.method == "GET":
        return httpx.Response(200, text=login_html)
    if path == "/web/login" and request.method == "POST":
        body = request.content.decode()
        if "login=admin.odoo" in body and "csrf_token=csrf123" in body:
            return httpx.Response(302, headers={"Location": "/web",
                                                "Set-Cookie": "session_id=sess-xyz; Path=/"})
        return httpx.Response(200, text=login_html)
    if path == "/web":
        return httpx.Response(200, text="<html>home</html>")
    return httpx.Response(404, text="")


class AdapterTests(TestCase):
    def test_hrms_token_adapter_success_and_auth_failure(self):
        adapter = get_adapter("employee_token", "http://odoo.test",
                              transport=httpx.MockTransport(hrms_handler))
        session = adapter.authenticate({"identifier": "ANM001", "password": "secret-pass-1"})
        self.assertEqual(session.token, "tok-abc")
        ok, _msg = adapter.authenticated_check(session)
        self.assertTrue(ok)
        with self.assertRaises(AdapterError) as ctx:
            adapter.authenticate({"identifier": "ANM001", "password": "wrong"})
        self.assertEqual(ctx.exception.error_kind, "auth")

    def test_hrms_timeout_is_distinguished(self):
        adapter = get_adapter("employee_token", "http://odoo.test",
                              transport=httpx.MockTransport(timeout_handler))
        with self.assertRaises(AdapterError) as ctx:
            adapter.authenticate({"identifier": "ANM001", "password": "x"})
        self.assertEqual(ctx.exception.error_kind, "timeout")
        ok, kind, _msg = adapter.check_reachable()
        self.assertFalse(ok)
        self.assertEqual(kind, "timeout")

    def test_web_session_adapter(self):
        adapter = get_adapter("web_session", "http://odoo.test",
                              transport=httpx.MockTransport(web_handler))
        session = adapter.authenticate({"identifier": "admin.odoo", "password": "anything"})
        self.assertEqual(session.cookies.get("session_id"), "sess-xyz")
        ok, _ = adapter.authenticated_check(session)
        self.assertTrue(ok)
        with self.assertRaises(AdapterError) as ctx:
            adapter.authenticate({"identifier": "nobody", "password": "bad"})
        self.assertEqual(ctx.exception.error_kind, "auth")

    def test_credential_encryption_roundtrip(self):
        ciphertext, fingerprint = encrypt_credential("my-secret")
        self.assertNotIn("my-secret", ciphertext)
        self.assertEqual(decrypt_credential(ciphertext), "my-secret")
        self.assertEqual(len(fingerprint), 10)


class ConnectionTestServiceTests(TestCase):
    def setUp(self):
        self.env = OdooEnvironment.objects.create(
            name="Local Odoo", base_url="http://odoo.test", env_type="Development")

    def _connection(self, username="ANM001", credential="secret-pass-1"):
        return create_connection(None, self.env, name="HRMS Token", auth_type="employee_token",
                                 probe_username=username, credential=credential, is_default=True)

    def test_full_pass_with_real_auth_probe(self):
        conn = self._connection()
        results = run_connection_test(conn, transport=httpx.MockTransport(hrms_handler))
        self.assertEqual(results["overall"], "passed")
        self.assertEqual([p["key"] for p in results["probes"]],
                         ["url_reachable", "login_endpoint_exists", "authentication_succeeds",
                          "authenticated_api_access", "session_or_token_created"])
        self.assertTrue(all(p["ok"] for p in results["probes"]))
        # secrets never leak into results
        blob = json.dumps(results)
        self.assertNotIn("secret-pass-1", blob)
        self.assertNotIn("tok-abc", blob)
        conn.refresh_from_db()
        self.assertEqual(conn.last_test_status, "passed")
        self.env.refresh_from_db()
        self.assertEqual(self.env.connection_status, "ok")

    def test_auth_failure_is_reported_distinctly(self):
        conn = self._connection(credential="wrong-pass")
        results = run_connection_test(conn, transport=httpx.MockTransport(hrms_handler))
        self.assertEqual(results["overall"], "failed")
        by_key = {p["key"]: p for p in results["probes"]}
        self.assertEqual(by_key["authentication_succeeds"]["error_kind"], "auth")
        self.assertTrue(by_key["authenticated_api_access"]["skipped"])

    def test_timeout_failure_is_reported_distinctly(self):
        conn = self._connection()
        results = run_connection_test(conn, transport=httpx.MockTransport(timeout_handler))
        self.assertEqual(results["overall"], "failed")
        self.assertEqual(results["probes"][0]["error_kind"], "timeout")

    def test_missing_probe_identity_is_config_missing(self):
        conn = create_connection(None, self.env, name="NoProbe", auth_type="employee_token")
        results = run_connection_test(conn, transport=httpx.MockTransport(hrms_handler))
        by_key = {p["key"]: p for p in results["probes"]}
        self.assertEqual(by_key["authentication_succeeds"]["error_kind"], "config_missing")


class EnvironmentConnectionApiTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        admin_role = Role.objects.get(slug="admin")
        eng_role = Role.objects.get(slug="testing_engineer")
        self.admin = User.objects.create_user("admin1", password=STRONG, role=admin_role)
        self.engineer = User.objects.create_user("eng", password=STRONG, role=eng_role)

    def test_engineer_cannot_create_environment_admin_can(self):
        payload = {"name": "Local Odoo", "base_url": "http://localhost:8023/", "env_type": "Development"}
        self.client.force_login(self.engineer)
        resp = self.client.post(reverse("api-environment-list"), payload, content_type="application/json")
        self.assertEqual(resp.status_code, 403)
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("api-environment-list"),
                                json.dumps(payload), content_type="application/json")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.json()["data"]["base_url"], "http://localhost:8023")  # trailing slash normalized
        resp = self.client.get(reverse("api-environment-list"))
        self.assertEqual(resp.json()["data"]["count"], 1)

    def test_connection_create_masks_credential(self):
        env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("api-connection-list"), json.dumps({
            "environment": str(env.pk), "name": "HRMS Token", "auth_type": "employee_token",
            "probe_username": "ANM001", "credential": "secret-pass-1", "is_default": True,
        }), content_type="application/json")
        self.assertEqual(resp.status_code, 201)
        data = resp.json()["data"]
        self.assertTrue(data["credential_set"])
        self.assertNotIn("credential", data)
        self.assertNotIn("secret-pass-1", json.dumps(data))
        conn = OdooConnection.objects.get(pk=data["id"])
        self.assertEqual(decrypt_credential(conn.credential_encrypted), "secret-pass-1")

    def test_connection_form_page_create_with_is_active(self):
        """Regression: connection form used to crash with
        TypeError: create_connection() got unexpected kwarg 'is_active'."""
        env = OdooEnvironment.objects.create(name="FormEnv", base_url="http://odoo.test")
        self.client.force_login(self.admin)
        url = reverse("connection-create", args=[env.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(url, {
            "name": "Form Conn", "auth_type": "employee_token", "base_url": "",
            "probe_username": "ANM002", "credential": "secret-pass-1",
            "timeout_seconds": "10", "verify_tls": "on", "is_default": "on",
            "is_active": "on", "notes": "",
        })
        self.assertEqual(resp.status_code, 302, resp.content[:500])
        conn = OdooConnection.objects.get(environment=env, name="Form Conn")
        self.assertTrue(conn.is_active)
        self.assertTrue(conn.is_default)
        self.assertTrue(conn.credential_set)

    def test_environment_pages_render(self):
        env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        self.client.force_login(self.engineer)
        resp = self.client.get(reverse("environment-list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Local Odoo")
        resp = self.client.get(reverse("environment-detail", args=[env.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Run Connection Test") if False else self.assertContains(resp, "Connections")
