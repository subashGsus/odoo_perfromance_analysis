"""Stage 3 tests: user groups service/API (env consistency, member replacement)."""
import json

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from modules.accounts.models import Role
from modules.environments.models import OdooEnvironment
from modules.test_users.services.users import create_test_user
from modules.user_groups.models import TestUserGroup
from modules.user_groups.services.groups import create_group, set_group_members

User = get_user_model()
STRONG = "Engineer#2026x"


class GroupTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env1 = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        self.env2 = OdooEnvironment.objects.create(name="Odoo.sh", base_url="https://x.odoo.sh",
                                                   env_type="Production")
        self.u1 = create_test_user(None, self.env1, employee_code="ANM001", password="pass-one-12")
        self.u2 = create_test_user(None, self.env1, employee_code="ANM002", password="pass-two-12")
        self.u_other = create_test_user(None, self.env2, employee_code="ANM001", password="pass-x-12345")
        eng_role = Role.objects.get(slug="testing_engineer")
        self.engineer = User.objects.create_user("eng", password=STRONG, role=eng_role)

    def test_create_group_counts(self):
        group = create_group(None, self.env1, name="HRMS Employees – 100",
                             user_ids=[self.u1.pk, self.u2.pk])
        self.assertEqual(group.users.count(), 2)
        self.assertEqual(group.active_users.count(), 2)

    def test_cross_environment_user_rejected(self):
        with self.assertRaises(ValidationError):
            create_group(None, self.env1, name="Bad", user_ids=[self.u_other.pk])

    def test_members_api_replace(self):
        group = create_group(None, self.env1, name="G1", user_ids=[self.u1.pk])
        self.client.force_login(self.engineer)
        resp = self.client.put(reverse("api-user-group-members", args=[group.pk]),
                               json.dumps({"user_ids": [str(self.u2.pk)]}),
                               content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"]["user_count"], 1)
        group.refresh_from_db()
        self.assertEqual(list(group.users.values_list("employee_code", flat=True)), ["ANM002"])

    def test_members_api_cross_env_400(self):
        group = create_group(None, self.env1, name="G2")
        self.client.force_login(self.engineer)
        resp = self.client.put(reverse("api-user-group-members", args=[group.pk]),
                               json.dumps({"user_ids": [str(self.u_other.pk)]}),
                               content_type="application/json")
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.json()["success"])

    def test_group_pages_render_and_post_members(self):
        group = create_group(None, self.env1, name="Page Group")
        self.client.force_login(self.engineer)
        resp = self.client.get(reverse("user-group-list"))
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(reverse("user-group-detail", args=[group.pk]),
                                {"user_ids": [str(self.u1.pk), str(self.u2.pk)]})
        self.assertEqual(resp.status_code, 302)
        group.refresh_from_db()
        self.assertEqual(group.users.count(), 2)
