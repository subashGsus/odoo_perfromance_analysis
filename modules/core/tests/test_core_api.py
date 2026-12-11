"""Stage 2 core tests: health envelope, encryption round-trip, dashboard summary API."""
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from modules.accounts.models import Role
from modules.core.encryption import CredentialCipher, get_cipher

User = get_user_model()


class ApiDocsPageTests(TestCase):
    def test_api_doc_page_renders_for_logged_in_user(self):
        from modules.accounts.models import Role
        from django.contrib.auth import get_user_model

        call_command("seed_roles", verbosity=0)
        user = get_user_model().objects.create_user(
            "viewer1", password="Viewer#2026x", role=Role.objects.get(slug="report_viewer"))
        self.client.force_login(user)
        resp = self.client.get(reverse("api-docs"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "/api/environments/")
        self.assertContains(resp, "API Documentation")


class HealthAndEnvelopeTests(TestCase):
    def test_health_envelope_shape(self):
        resp = self.client.get(reverse("api-health"))
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertTrue(payload["success"])
        self.assertIsNone(payload["errors"])
        self.assertEqual(payload["data"]["status"], "ok")

    def test_anonymous_api_is_401_or_403_envelope(self):
        resp = self.client.get(reverse("api-dashboard-summary"))
        self.assertIn(resp.status_code, (401, 403))
        payload = resp.json()
        self.assertFalse(payload["success"])
        self.assertIn("errors", payload)


class EncryptionTests(TestCase):
    def test_round_trip_and_prefix(self):
        cipher = get_cipher()
        token = cipher.encrypt("s3cret-password")
        self.assertTrue(token.startswith("v1:"))
        self.assertNotIn("s3cret", token)
        self.assertEqual(cipher.decrypt(token), "s3cret-password")
        self.assertEqual(len(CredentialCipher.fingerprint("s3cret-password")), 10)

    def test_missing_key_raises_clear_error(self):
        from django.core.exceptions import ImproperlyConfigured

        with self.assertRaises(ImproperlyConfigured):
            CredentialCipher("")


class DashboardSummaryTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        role = Role.objects.get(slug="report_viewer")
        self.viewer = User.objects.create_user("viewer1", password="Viewer#2026x", role=role)

    def test_summary_counts_and_honest_unavailable(self):
        self.client.force_login(self.viewer)
        resp = self.client.get(reverse("api-dashboard-summary"))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()["data"]
        self.assertEqual(data["roles_total"], 5)
        self.assertEqual(data["platform_users_total"], 1)
        self.assertEqual(data["executions_total"], 0)  # real count (Stage 6 wiring)
        self.assertEqual(data["open_issues_total"], 0)
        self.assertEqual(len(data["trend_14d"]["labels"]), 15)
        for key in ("environments_total", "test_users_total", "api_endpoints_total",
                    "scenarios_total", "executions_running", "executions_successful",
                    "executions_failed", "performance", "recent_executions", "recent_issues"):
            self.assertIn(key, data)
