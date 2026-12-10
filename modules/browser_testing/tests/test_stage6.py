"""Stage 6 tests: browser runner persistence (fake runner) + API permission guards."""
import json

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from modules.accounts.models import Role
from modules.browser_testing.models import BrowserTestResult
from modules.browser_testing.services.runner import run_browser_test
from modules.environments.models import OdooEnvironment

User = get_user_model()
STRONG = "Engineer#2026x"


def fake_passing_runner(**kwargs):
    assert kwargs["browser_name"] in ("chromium", "firefox", "webkit")
    return {
        "http_status": 200, "final_url": kwargs["base_url"] + "/web", "page_title": "Odoo",
        "login_attempted": bool(kwargs["identity"]), "login_ok": False,
        "navigation_ms": 1200.0, "dom_content_loaded_ms": 800.0, "lcp_ms": 1500.0,
        "failed_requests": [], "js_exceptions": [], "console_errors": [],
        "status": "passed", "error_message": "", "duration_ms": 2100.0,
    }


def fake_js_error_runner(**kwargs):
    raw = fake_passing_runner(**kwargs)
    raw["js_exceptions"] = ["TypeError: boom"]
    raw["status"] = "failed"
    return raw


class BrowserServiceTests(TestCase):
    def setUp(self):
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")

    def test_fake_runner_persists_passed_result(self):
        row = run_browser_test(None, self.env, browser_name="chromium", runner=fake_passing_runner)
        self.assertEqual(row.status, "passed")
        self.assertEqual(row.navigation_ms, 1200.0)
        self.assertEqual(BrowserTestResult.objects.count(), 1)

    def test_js_exceptions_mark_failed(self):
        row = run_browser_test(None, self.env, runner=fake_js_error_runner)
        self.assertEqual(row.status, "failed")
        self.assertEqual(row.js_exceptions, ["TypeError: boom"])

    def test_unknown_browser_rejected(self):
        with self.assertRaises(ValueError):
            run_browser_test(None, self.env, browser_name="netscape", runner=fake_passing_runner)


class BrowserApiGuardTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        self.engineer = User.objects.create_user(
            "eng", password=STRONG, role=Role.objects.get(slug="testing_engineer"))
        self.viewer = User.objects.create_user(
            "viewer1", password=STRONG, role=Role.objects.get(slug="report_viewer"))

    def test_viewer_cannot_run_browser(self):
        self.client.force_login(self.viewer)
        resp = self.client.post(reverse("api-browser-run"),
                                json.dumps({"environment": str(self.env.pk)}),
                                content_type="application/json")
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(BrowserTestResult.objects.count(), 0)

    def test_engineer_invalid_browser_400_without_launching(self):
        self.client.force_login(self.engineer)
        resp = self.client.post(reverse("api-browser-run"),
                                json.dumps({"environment": str(self.env.pk), "browser": "netscape"}),
                                content_type="application/json")
        self.assertEqual(resp.status_code, 400)

    def test_browser_pages_render(self):
        self.client.force_login(self.engineer)
        resp = self.client.get(reverse("browser-test-list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Playwright")
