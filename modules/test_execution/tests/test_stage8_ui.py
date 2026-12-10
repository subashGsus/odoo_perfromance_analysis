"""Stage 8 UI flow tests: Apply & Start one-click + live log box data."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from modules.accounts.models import Role
from modules.environments.models import OdooEnvironment
from modules.test_execution.models import ExecutionStatus, TestExecution, TestExecutionLog
from modules.test_execution.services.executions import create_execution
from modules.test_scenarios.models import TestScenario
from modules.test_users.services.users import create_test_user
from modules.user_groups.services.groups import create_group

User = get_user_model()
STRONG = "Engineer#2026x"


class ApplyAndStartUiTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        user = create_test_user(None, self.env, employee_code="ANM001", password="pass-one-12")
        self.group = create_group(None, self.env, name="G", user_ids=[user.pk])
        self.scenario = TestScenario.objects.create(name="Daily", environment=self.env, module="HRMS")
        from modules.test_scenarios.models import ScenarioStep

        ScenarioStep.objects.create(scenario=self.scenario, order=1, step_name="Login",
                                    custom_path="/api/v1/hrms/auth/login", method="POST")
        self.engineer = User.objects.create_user(
            "eng", password=STRONG, role=Role.objects.get(slug="testing_engineer"))
        self.client.force_login(self.engineer)

    def _post(self, action=None, **overrides):
        data = {
            "name": "UI Pilot", "environment": str(self.env.pk), "scenario": str(self.scenario.pk),
            "user_groups": [str(self.group.pk)], "vu_preset": "custom", "user_count_custom": "1",
            "spawn_rate": "1", "duration_seconds": "30", "think_time_min": "1",
            "think_time_max": "2", "timeout_seconds": "10", "locustfile": "hrms",
        }
        data.update(overrides)
        if action:
            data["action"] = action
        return self.client.post(reverse("execution-create"), data)

    def test_create_page_has_apply_and_start_button(self):
        resp = self.client.get(reverse("execution-create"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Apply &amp; Start Load Test")

    def test_create_page_has_300_in_1sec_quick_fill(self):
        resp = self.client.get(reverse("execution-create"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="quick300Btn"')
        self.assertContains(resp, "300 users in 1 sec")
        self.assertContains(resp, "spawn rate = <strong>300</strong>")

    def test_300_users_at_spawn_300_accepted_by_form_and_start_validation(self):
        """300 VU + spawn 300/s (= all spawn within 1s) passes the create
        form and start-time configuration validation (limit is 500)."""
        from modules.test_execution.services.executions import validate_configuration

        resp = self._post(vu_preset="300", user_count_custom="", spawn_rate="300")
        self.assertRedirects(resp, reverse("execution-detail", args=[TestExecution.objects.get().pk]),
                             fetch_redirect_response=False)
        execution = TestExecution.objects.get()
        self.assertEqual(execution.status, ExecutionStatus.DRAFT)
        self.assertEqual(execution.configuration.user_count, 300)
        self.assertEqual(execution.configuration.spawn_rate, 300)
        validate_configuration(execution.configuration)  # must not raise

    def test_apply_and_start_redirects_live_and_queues(self):
        with mock.patch("modules.test_execution.services.executions.launch_execution", return_value=True):
            resp = self._post(action="start")
        execution = TestExecution.objects.get()
        self.assertRedirects(resp, reverse("execution-live", args=[execution.pk]), fetch_redirect_response=False)
        self.assertEqual(execution.status, ExecutionStatus.QUEUED)

    def test_default_action_creates_draft(self):
        resp = self._post()
        execution = TestExecution.objects.get()
        self.assertRedirects(resp, reverse("execution-detail", args=[execution.pk]), fetch_redirect_response=False)
        self.assertEqual(execution.status, ExecutionStatus.DRAFT)

    def test_live_page_and_api_include_logs(self):
        from modules.load_testing.models import TestConfiguration

        config = TestConfiguration.objects.create(
            name="LiveLog", environment=self.env, scenario=self.scenario, user_count=1)
        execution = create_execution(self.engineer, config)
        TestExecutionLog.objects.create(execution=execution, level="info", message="hello from supervisor")
        resp = self.client.get(reverse("execution-live", args=[execution.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Execution Log (live)")
        self.assertContains(resp, 'id="liveLogs"')
        resp = self.client.get(reverse("api-monitoring-live", args=[execution.pk]))
        logs = resp.json()["data"]["logs"]
        self.assertTrue(any("hello from supervisor" in entry["message"] for entry in logs))
