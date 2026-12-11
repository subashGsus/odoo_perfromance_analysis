"""Stage 4 tests: HRMS seed catalog, discovery, registry API guards."""
import json
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from modules.accounts.models import Role
from modules.api_registry.models import APIEndpoint
from modules.api_registry.services.discovery import import_openapi_json, scan_addon_directory
from modules.environments.models import OdooEnvironment

User = get_user_model()
STRONG = "Engineer#2026x"


class SeedCatalogTests(TestCase):
    def setUp(self):
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")

    def test_seed_hrms_apis_counts_and_flags(self):
        call_command("seed_hrms_apis", environment_name="Local Odoo", verbosity=0)
        endpoints = APIEndpoint.objects.filter(environment=self.env)
        self.assertEqual(endpoints.count(), 28)  # 24 verified + 4 Stage-4 expense routes
        self.assertEqual(endpoints.filter(is_active=True).count(), 24)
        pending = endpoints.filter(requires_odoo_deployment=True)
        self.assertEqual(pending.count(), 4)
        self.assertTrue(all(not e.is_active for e in pending))
        self.assertTrue(APIEndpoint.objects.filter(path="/api/v1/hrms/auth/login", method="POST").exists())
        self.assertTrue(APIEndpoint.objects.filter(path="/api/v1/hrms/payslips/{{slip_id}}/pdf").exists())
        # idempotent
        call_command("seed_hrms_apis", environment_name="Local Odoo", verbosity=0)
        self.assertEqual(APIEndpoint.objects.filter(environment=self.env).count(), 28)


class DiscoveryTests(TestCase):
    def test_static_scan_creates_inactive_drafts(self):
        with tempfile.TemporaryDirectory() as tmp:
            addon = Path(tmp)
            (addon / "controllers").mkdir()
            (addon / "controllers" / "sample.py").write_text(
                "from odoo import http\n"
                "class C(http.Controller):\n"
                "    @http.route('/api/v1/hrms/leaves/balance', type='http', auth='none', methods=['GET'], csrf=False)\n"
                "    def bal(self): pass\n"
                "    @http.route('/web/dataset/call', type='json', auth='user', methods=['POST'])\n"
                "    def call(self): pass\n",
                encoding="utf-8")
            found = scan_addon_directory(addon)
            self.assertEqual(len(found), 2)
            by_path = {e["path"]: e for e in found}
            self.assertEqual(by_path["/api/v1/hrms/leaves/balance"]["auth_method"], "employee_token")
            self.assertEqual(by_path["/api/v1/hrms/leaves/balance"]["module"], "Leave")

    def test_openapi_import(self):
        spec = {"openapi": "3.0.0", "paths": {
            "/mrp/productions": {"get": {"summary": "List productions"}},
            "/mrp/productions/{id}": {"post": {"summary": "Update production"}},
        }}
        result = import_openapi_json(json.dumps(spec).encode(), filename="api.json")
        self.assertEqual(result["created"], 2)
        created = APIEndpoint.objects.filter(source="discovery-openapi")
        self.assertEqual(created.count(), 2)
        self.assertTrue(all(not e.is_active for e in created))
        self.assertEqual(created.first().module, "Manufacturing")


class RegistryApiTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        eng = User.objects.create_user("eng", password=STRONG, role=Role.objects.get(slug="testing_engineer"))
        viewer = User.objects.create_user("viewer1", password=STRONG, role=Role.objects.get(slug="report_viewer"))
        self.eng, self.viewer = eng, viewer

    def test_viewer_cannot_create_engineer_can_duplicate_rejected(self):
        payload = {"environment": str(self.env.pk), "name": "Balance", "module": "Leave",
                   "path": "/api/v1/hrms/leaves/balance", "method": "GET", "auth_method": "employee_token"}
        self.client.force_login(self.viewer)
        resp = self.client.post(reverse("api-endpoint-list"), json.dumps(payload), content_type="application/json")
        self.assertEqual(resp.status_code, 403)
        self.client.force_login(self.eng)
        resp = self.client.post(reverse("api-endpoint-list"), json.dumps(payload), content_type="application/json")
        self.assertEqual(resp.status_code, 201)
        resp = self.client.post(reverse("api-endpoint-list"), json.dumps(payload), content_type="application/json")
        self.assertEqual(resp.status_code, 400)  # duplicate method+path in env

    def test_registry_pages_render(self):
        self.client.force_login(self.eng)
        resp = self.client.get(reverse("api-registry-list"))
        self.assertEqual(resp.status_code, 200)
        resp = self.client.get(reverse("api-registry-discovery"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Static scan")
