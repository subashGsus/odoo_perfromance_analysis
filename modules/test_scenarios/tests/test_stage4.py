"""Stage 4 tests: preset seeding, builder save, duplicate, permissions."""
import json

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from modules.accounts.models import Role
from modules.environments.models import OdooEnvironment
from modules.test_scenarios.models import ScenarioStep, TestScenario

User = get_user_model()
STRONG = "Engineer#2026x"


class PresetSeedTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        call_command("seed_hrms_apis", environment_name="Local Odoo", verbosity=0)
        call_command("seed_scenarios", environment_name="Local Odoo", verbosity=0)

    def test_presets_created_with_steps(self):
        presets = TestScenario.objects.filter(is_preset=True)
        self.assertEqual(presets.count(), 3)
        daily = presets.get(name="HRMS Employee Daily Usage")
        self.assertEqual(daily.steps.count(), 6)
        apply_flow = presets.get(name="HRMS Apply Flow")
        self.assertEqual(apply_flow.steps.count(), 8)
        mfg = presets.get(name="Manufacturing Daily Usage")
        self.assertEqual(mfg.steps.count(), 7)
        # expense step resolved to the (inactive pending-deploy) registry endpoint
        expense_step = apply_flow.steps.get(step_name="Apply expense")
        self.assertIsNotNone(expense_step.endpoint_id)
        self.assertEqual(expense_step.endpoint.path, "/api/v1/hrms/expenses/apply")
        # idempotent re-seed
        call_command("seed_scenarios", environment_name="Local Odoo", verbosity=0)
        self.assertEqual(TestScenario.objects.filter(is_preset=True).count(), 3)


class BuilderTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        call_command("seed_hrms_apis", environment_name="Local Odoo", verbosity=0)
        call_command("seed_scenarios", environment_name="Local Odoo", verbosity=0)
        self.engineer = User.objects.create_user(
            "eng", password=STRONG, role=Role.objects.get(slug="testing_engineer"))
        self.viewer = User.objects.create_user(
            "viewer1", password=STRONG, role=Role.objects.get(slug="report_viewer"))
        self.scenario = TestScenario.objects.get(name="HRMS Employee Daily Usage")

    def test_builder_page_and_save_steps(self):
        self.client.force_login(self.engineer)
        resp = self.client.get(reverse("scenario-builder", args=[self.scenario.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Login")
        post_data = {
            "step_name_0": "Renamed login", "step_endpoint_0": "", "step_custom_path_0": "/api/v1/hrms/auth/login",
            "step_method_0": "POST", "step_payload_0": '{"employee_code": "{{employee_code}}"}',
            "step_query_0": "{}", "step_expected_0": "200", "step_wait_0": "1.5", "step_weight_0": "1",
            "step_enabled_0": "on",
            "step_name_1": "Second", "step_endpoint_1": "", "step_custom_path_1": "/api/v1/hrms/leaves/balance",
            "step_method_1": "GET", "step_payload_1": "{}", "step_query_1": "{}",
            "step_expected_1": "200", "step_wait_1": "0", "step_weight_1": "2",
            # step_enabled_1 intentionally absent -> disabled
        }
        resp = self.client.post(reverse("scenario-builder", args=[self.scenario.pk]), post_data)
        self.assertEqual(resp.status_code, 302)
        steps = list(self.scenario.steps.order_by("order"))
        self.assertEqual(len(steps), 2)
        self.assertEqual(steps[0].step_name, "Renamed login")
        self.assertEqual(steps[0].wait_seconds_after, 1.5)
        self.assertFalse(steps[1].enabled)

    def test_builder_invalid_json_rejected_without_saving(self):
        self.client.force_login(self.engineer)
        before = self.scenario.steps.count()
        resp = self.client.post(reverse("scenario-builder", args=[self.scenario.pk]), {
            "step_name_0": "Bad", "step_endpoint_0": "", "step_custom_path_0": "/x",
            "step_method_0": "GET", "step_payload_0": "{not json", "step_query_0": "{}",
            "step_expected_0": "200", "step_wait_0": "0", "step_weight_0": "1", "step_enabled_0": "on",
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.scenario.steps.count(), before)

    def test_viewer_can_view_but_cannot_save_or_duplicate(self):
        self.client.force_login(self.viewer)
        resp = self.client.get(reverse("scenario-list"))
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(reverse("scenario-builder", args=[self.scenario.pk]), {})
        self.assertEqual(resp.status_code, 403)
        resp = self.client.post(reverse("api-scenario-duplicate", args=[self.scenario.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_duplicate_via_api(self):
        self.client.force_login(self.engineer)
        resp = self.client.post(reverse("api-scenario-duplicate", args=[self.scenario.pk]))
        self.assertEqual(resp.status_code, 201)
        copy = TestScenario.objects.get(pk=resp.json()["data"]["id"])
        self.assertFalse(copy.is_preset)
        self.assertEqual(copy.steps.count(), self.scenario.steps.count())

    def test_config_pages_render(self):
        self.client.force_login(self.viewer)
        resp = self.client.get(reverse("hrms-config"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "/api/v1/hrms/auth/login")
        resp = self.client.get(reverse("manufacturing-config"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Safety rules")
