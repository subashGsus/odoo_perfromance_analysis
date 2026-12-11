"""Stage 8 completion tests: notifications, audit page, settings page."""
import json

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from modules.accounts.models import Role
from modules.audit_logs.services.audit import record_audit
from modules.notifications.services.notify import notify_user

User = get_user_model()
STRONG = "Engineer#2026x"


class NotificationTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.user = User.objects.create_user(
            "eng", password=STRONG, role=Role.objects.get(slug="testing_engineer"))

    def test_notify_and_mark_read_flow(self):
        note = notify_user(self.user, "Execution completed", "20 VU done", level="success",
                           link="/executions/x/results/")
        self.assertIsNotNone(note)
        self.client.force_login(self.user)
        resp = self.client.get(reverse("api-notification-list"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"]["count"], 1)
        resp = self.client.post(reverse("api-notification-read", args=[note.pk]),
                                json.dumps({}), content_type="application/json")
        self.assertTrue(resp.json()["data"]["is_read"])
        resp = self.client.get(reverse("notification-list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Execution completed")


class AuditAndSettingsPageTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.admin = User.objects.create_user(
            "adm", password=STRONG, role=Role.objects.get(slug="admin"))
        self.engineer = User.objects.create_user(
            "eng", password=STRONG, role=Role.objects.get(slug="testing_engineer"))
        record_audit(self.admin, "test.action", "test.Entity", "1", "Did a thing")

    def test_audit_page_and_api(self):
        # audit.view is held by pt_manager/admin/super_admin — not testing_engineer
        self.client.force_login(self.engineer)
        self.assertEqual(self.client.get(reverse("audit-log-list")).status_code, 403)
        manager = User.objects.create_user(
            "mgr", password=STRONG, role=Role.objects.get(slug="pt_manager"))
        self.client.force_login(manager)
        resp = self.client.get(reverse("audit-log-list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "test.action")
        resp = self.client.get(reverse("api-audit-log-list"))
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(resp.json()["data"]["count"], 1)

    def test_settings_page_super_admin_only(self):
        self.client.force_login(self.engineer)
        resp = self.client.get(reverse("platform-settings"))
        self.assertEqual(resp.status_code, 403)
        root = User.objects.create_superuser("rootx", password=STRONG)
        self.client.force_login(root)
        resp = self.client.get(reverse("platform-settings"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Safety limits")
        resp = self.client.get(reverse("api-platform-settings"))
        self.assertEqual(resp.status_code, 403 if False else 200)  # superuser passes PlatformPermission
        data = resp.json()["data"]
        self.assertIn("limits", data)
        self.assertNotIn("ENCRYPTION_KEY", json.dumps(data))
