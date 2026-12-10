"""Stage 7 tests: report generation formats, comparison deltas, secret-free files, API guards."""
import csv
import io
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from modules.accounts.models import Role
from modules.environments.models import OdooEnvironment
from modules.load_testing.models import APIExecutionResult, UserExecutionResult
from modules.monitoring.models import PerformanceIssue
from modules.reports.models import TestReport
from modules.reports.services.data import build_comparison_data, pct_change
from modules.reports.services.generator import generate_report
from modules.test_execution.models import TestExecution
from modules.test_users.services.users import create_test_user

User = get_user_model()
STRONG = "Engineer#2026x"
SECRET = "do-not-leak-me-42"


def make_execution(env, *, planned, requests, errors, p95, suffix=""):
    now = timezone.now()
    execution = TestExecution.objects.create(
        status="completed", planned_users=planned, spawned_users=planned,
        authenticated_users=planned, login_success=planned, login_failures=0,
        total_requests=requests, total_errors=errors,
        started_at=now - timedelta(seconds=100), finished_at=now,
        config_snapshot={
            "configuration_name": f"Pilot {planned}VU{suffix}", "environment_id": str(env.pk),
            "environment_name": env.name, "environment_type": env.env_type,
            "base_url_host": env.base_url, "scenario_name": "HRMS Apply Flow",
            "execution_type": "sequential", "user_count": planned, "spawn_rate": 5,
            "duration_seconds": 100, "think_time_min": 1.0, "think_time_max": 2.0,
            "timeout_seconds": 10.0, "user_groups": [{"name": "HRMS All 300"}],
        })
    APIExecutionResult.objects.create(
        execution=execution, method="GET", path_label="/api/v1/hrms/leaves/balance",
        module="Leave", requests=requests, errors=errors, timeouts=0, avg_ms=p95 * 0.9,
        p50_ms=p95 * 0.8, p90_ms=p95 * 0.95, p95_ms=p95, p99_ms=p95 * 1.1, min_ms=10.0, max_ms=p95 * 1.2)
    APIExecutionResult.objects.create(
        execution=execution, method="POST", path_label="/api/v1/hrms/expenses/apply",
        module="Expense", requests=10, errors=0, timeouts=0, avg_ms=500.0,
        p50_ms=480.0, p90_ms=520.0, p95_ms=550.0, p99_ms=600.0, min_ms=300.0, max_ms=650.0)
    user = create_test_user(None, env, employee_code=f"ANM{planned:03d}", password=SECRET)
    UserExecutionResult.objects.create(
        execution=execution, test_user=user, employee_code=user.employee_code, login_ok=True,
        requests_count=10, errors_count=0)
    PerformanceIssue.objects.create(
        execution=execution, rule="endpoint_all_failing", severity="critical",
        title="Endpoint failing on every request: GET /api/v1/hrms/expenses/apply",
        endpoint_label="POST /api/v1/hrms/expenses/apply", module="Expense",
        evidence={"requests": 10}, possible_cause="Hypothesis (unverified): endpoint missing.",
        recommendation="Deploy the Odoo file.")
    return execution


class ReportGenerationTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        self.execution = make_execution(self.env, planned=20, requests=400, errors=20, p95=2000.0)
        self.engineer = User.objects.create_user(
            "eng", password=STRONG, role=Role.objects.get(slug="testing_engineer"))
        self.viewer = User.objects.create_user(
            "viewer1", password=STRONG, role=Role.objects.get(slug="report_viewer"))

    def _bytes(self, report):
        from pathlib import Path

        from django.conf import settings

        return (Path(settings.MEDIA_ROOT) / report.file_path).read_bytes()

    def test_xlsx_contains_sheets_and_no_secrets(self):
        report = generate_report(self.engineer, execution=self.execution,
                                 report_type="execution_summary", format="xlsx")
        self.assertEqual(report.status, "generated")
        raw = self._bytes(report)
        self.assertNotIn(SECRET.encode(), raw)
        self.assertNotIn(b"Bearer", raw)
        wb = load_workbook(io.BytesIO(raw))
        self.assertIn("Summary", wb.sheetnames)
        self.assertIn("API-wise", wb.sheetnames)
        self.assertIn("User-wise", wb.sheetnames)
        self.assertIn("Module-wise", wb.sheetnames)
        self.assertIn("Issues & Notes", wb.sheetnames)

    def test_csv_and_pdf_formats(self):
        csv_report = generate_report(self.engineer, execution=self.execution,
                                     report_type="api_wise", format="csv")
        text = self._bytes(csv_report).decode("utf-8")
        self.assertIn("/api/v1/hrms/leaves/balance", text)
        self.assertIn("Limitations", text)
        self.assertNotIn(SECRET, text)
        pdf_report = generate_report(self.engineer, execution=self.execution,
                                     report_type="execution_summary", format="pdf")
        raw = self._bytes(pdf_report)
        self.assertTrue(raw.startswith(b"%PDF"))
        self.assertGreater(len(raw), 2000)
        self.assertNotIn(SECRET.encode(), raw)

    def test_hrms_filter_and_error_report(self):
        from modules.reports.services.data import build_execution_report_data

        data = build_execution_report_data(self.execution, "hrms")
        self.assertTrue(all("/api/v1/hrms" in r["path"] for r in data["api_rows"]))
        err_data = build_execution_report_data(self.execution, "error_failure")
        self.assertTrue(all(r["errors"] > 0 for r in err_data["api_rows"]))

    def test_comparison_deltas(self):
        other = make_execution(self.env, planned=50, requests=1000, errors=100, p95=3000.0, suffix="b")
        data = build_comparison_data([self.execution, other])
        delta_map = {(d["metric"]): d["delta_pct"] for d in data["deltas"]}
        # error rate 5% -> 10% = +100%
        self.assertEqual(delta_map["error_rate_pct"], 100.0)
        # worst p95 2000 -> 3000 = +50%
        self.assertEqual(delta_map["worst_p95_ms"], 50.0)
        endpoint_deltas = {d["endpoint"]: d for d in data["endpoint_deltas"]}
        self.assertIn("GET /api/v1/hrms/leaves/balance", endpoint_deltas)
        self.assertEqual(pct_change(0, 5), None)
        report = generate_report(self.engineer, execution_ids=[str(self.execution.pk), str(other.pk)],
                                 report_type="comparison", format="xlsx")
        self.assertEqual(report.status, "generated")
        wb = load_workbook(io.BytesIO(self._bytes(report)))
        summary_text = " ".join(str(c.value) for row in wb["Summary"].iter_rows() for c in row if c.value)
        self.assertIn("Deltas vs baseline", summary_text)

    def test_api_generate_and_download_guards(self):
        self.client.force_login(self.viewer)
        resp = self.client.post(reverse("api-report-generate"), json.dumps({
            "execution": str(self.execution.pk), "report_type": "api_wise", "format": "csv"}),
            content_type="application/json")
        self.assertEqual(resp.status_code, 403)
        self.client.force_login(self.engineer)
        resp = self.client.post(reverse("api-report-generate"), json.dumps({
            "execution": str(self.execution.pk), "report_type": "api_wise", "format": "csv"}),
            content_type="application/json")
        self.assertEqual(resp.status_code, 201)
        report_id = resp.json()["data"]["id"]
        resp = self.client.get(reverse("api-report-download", args=[report_id]))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("attachment", resp.get("Content-Disposition", ""))
        # viewer (reports.download) may download too
        self.client.force_login(self.viewer)
        resp = self.client.get(reverse("api-report-download", args=[report_id]))
        self.assertEqual(resp.status_code, 200)

    def test_generate_invalid_comparison_rejected(self):
        self.client.force_login(self.engineer)
        resp = self.client.post(reverse("api-report-generate"), json.dumps({
            "report_type": "comparison", "format": "pdf",
            "execution_ids": [str(self.execution.pk)]}), content_type="application/json")
        self.assertEqual(resp.status_code, 400)
