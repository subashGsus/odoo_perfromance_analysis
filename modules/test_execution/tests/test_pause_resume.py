"""Cover prompt gaps: pause/resume lifecycle + DRF throttling configured."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from modules.accounts.models import Role
from modules.environments.models import OdooEnvironment
from modules.load_testing.models import TestConfiguration
from modules.test_execution.models import ExecutionStatus, TestExecution
from modules.test_execution.services.executions import create_execution, pause_execution, resume_execution
from modules.test_scenarios.models import TestScenario
from modules.test_users.services.users import create_test_user
from modules.user_groups.services.groups import create_group

User = get_user_model()
STRONG = "Engineer#2026x"


class PauseResumeTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        user = create_test_user(None, self.env, employee_code="ANM001", password="pass-one-12")
        self.group = create_group(None, self.env, name="G", user_ids=[user.pk])
        self.scenario = TestScenario.objects.create(name="S", environment=self.env, module="HRMS")
        self.config = TestConfiguration.objects.create(
            name="PR", environment=self.env, scenario=self.scenario, user_count=1)
        self.config.user_groups.set([self.group])
        self.engineer = User.objects.create_user(
            "eng", password=STRONG, role=Role.objects.get(slug="testing_engineer"))

    def _running(self):
        execution = create_execution(self.engineer, self.config)
        execution.status = ExecutionStatus.RUNNING
        execution.save(update_fields=["status"])
        return execution

    def test_pause_then_resume(self):
        execution = self._running()
        with mock.patch("modules.test_execution.services.executions.request_pause", return_value=True):
            paused = pause_execution(self.engineer, execution)
        self.assertEqual(paused.status, ExecutionStatus.PAUSED)
        with mock.patch("modules.test_execution.services.executions.request_resume", return_value=True):
            resumed = resume_execution(self.engineer, paused)
        self.assertEqual(resumed.status, ExecutionStatus.RUNNING)

    def test_pause_rejected_when_not_running(self):
        execution = create_execution(self.engineer, self.config)
        with self.assertRaises(ValidationError):
            pause_execution(self.engineer, execution)

    def test_pause_api(self):
        execution = self._running()
        self.client.force_login(self.engineer)
        with mock.patch("modules.test_execution.services.executions.request_pause", return_value=True):
            resp = self.client.post(reverse("api-execution-pause", args=[execution.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"]["status"], "paused")


class ThrottleConfigTests(TestCase):
    def test_throttle_classes_and_rates_configured(self):
        from django.conf import settings

        self.assertIn("rest_framework.throttling.UserRateThrottle",
                      settings.REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"])
        self.assertEqual(settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["user"], "300/min")
        self.assertEqual(settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["anon"], "30/min")
