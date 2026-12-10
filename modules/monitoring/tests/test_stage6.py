"""Stage 6 tests: bottleneck rules over crafted measured results + issues APIs."""
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modules.accounts.models import Role
from modules.environments.models import OdooEnvironment
from modules.load_testing.models import APIExecutionResult
from modules.monitoring.services.issues import analyze_execution
from modules.test_execution.models import TestExecution

User = get_user_model()
STRONG = "Engineer#2026x"


class BottleneckRuleTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        now = timezone.now()
        self.execution = TestExecution.objects.create(
            status="completed", planned_users=20, spawned_users=20, authenticated_users=16,
            login_success=16, login_failures=4, total_requests=640, total_errors=90,
            started_at=now - timedelta(seconds=120), finished_at=now,
            config_snapshot={"configuration_name": "Pilot", "scenario_name": "Apply Flow"})
        rows = [
            # endpoint, module, requests, errors, timeouts, avg, p95, p99
            ("/api/v1/hrms/expenses/apply", "Expense", 40, 40, 0, 2100.0, 2200.0, 2300.0),
            ("/api/v1/hrms/leaves/balance", "Leave", 400, 40, 0, 2400.0, 3800.0, 3900.0),
            ("/api/v1/hrms/attendance", "Attendance", 100, 0, 0, 5000.0, 9000.0, 20000.0),
            ("/api/v1/hrms/onduty/apply", "OD", 100, 10, 10, 2100.0, 2500.0, 2600.0),
        ]
        for path, module, req, err, timeouts, avg, p95, p99 in rows:
            APIExecutionResult.objects.create(
                execution=self.execution, method="GET" if "apply" not in path else "POST",
                path_label=path, module=module, requests=req, errors=err, timeouts=timeouts,
                avg_ms=avg, p50_ms=avg * 0.9, p95_ms=p95, p99_ms=p99, min_ms=100.0, max_ms=p99)

    def test_rules_fire_with_evidence_and_hypothesis_separation(self):
        analyze_execution(self.execution)
        rules = set(self.execution.issues.values_list("rule", flat=True))
        self.assertIn("endpoint_all_failing", rules)
        self.assertIn("endpoint_error_rate", rules)
        self.assertIn("endpoint_p95_high", rules)
        self.assertIn("endpoint_tail_latency", rules)
        self.assertIn("endpoint_timeouts", rules)
        self.assertIn("login_failure_rate", rules)
        self.assertIn("overall_error_rate", rules)
        expense_issue = self.execution.issues.get(rule="endpoint_all_failing")
        self.assertEqual(expense_issue.severity, "critical")
        self.assertEqual(expense_issue.evidence["requests"], 40)
        self.assertTrue(expense_issue.possible_cause.startswith("Hypothesis"))
        self.assertIn("404", expense_issue.possible_cause)

    def test_analysis_is_idempotent(self):
        analyze_execution(self.execution)
        first_count = self.execution.issues.count()
        analyze_execution(self.execution)
        self.assertEqual(self.execution.issues.count(), first_count)

    def test_sudden_spike_rule_fires(self):
        from modules.load_testing.models import PerformanceMetric

        now = timezone.now() - timedelta(minutes=10)
        for i in range(3):  # first third: fast buckets
            PerformanceMetric.objects.create(
                execution=self.execution, bucket_start=now + timedelta(seconds=i * 5),
                path_label="/api/v1/hrms/leaves/balance", method="GET", module="Leave",
                requests=20, errors=0, timeouts=0, sum_ms=2000.0)  # avg 100ms
        for i in range(3, 9):  # later buckets: 5x slower
            if i < 6:
                continue
            PerformanceMetric.objects.create(
                execution=self.execution, bucket_start=now + timedelta(seconds=i * 5),
                path_label="/api/v1/hrms/leaves/balance", method="GET", module="Leave",
                requests=20, errors=0, timeouts=0, sum_ms=10000.0)  # avg 500ms
        analyze_execution(self.execution)
        spike = self.execution.issues.filter(rule="endpoint_sudden_spike").first()
        self.assertIsNotNone(spike)
        self.assertGreater(spike.evidence["spike_ratio"], 1.5)

    def test_issues_api_and_analyze_permissions(self):
        viewer = User.objects.create_user(
            "viewer1", password=STRONG, role=Role.objects.get(slug="report_viewer"))
        engineer = User.objects.create_user(
            "eng", password=STRONG, role=Role.objects.get(slug="testing_engineer"))
        self.client.force_login(viewer)
        resp = self.client.get(reverse("api-monitoring-execution-issues", args=[self.execution.pk]))
        self.assertEqual(resp.status_code, 200)  # no issues yet, still 200
        resp = self.client.post(reverse("api-monitoring-analyze", args=[self.execution.pk]))
        self.assertEqual(resp.status_code, 403)  # viewer lacks executions.run
        self.client.force_login(engineer)
        resp = self.client.post(reverse("api-monitoring-analyze", args=[self.execution.pk]),
                                json.dumps({}), content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(resp.json()["data"]["total_issues"], 5)
        resp = self.client.get(reverse("monitoring-execution-issues", args=[self.execution.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Measured evidence")
        self.assertContains(resp, "Hypothesis")
