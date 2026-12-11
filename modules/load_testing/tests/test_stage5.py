"""Stage 5 tests: allocation, manifest, ingestion/percentiles, execution lifecycle, live API."""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone as dj_tz

from modules.accounts.models import Role
from modules.api_registry.models import APIEndpoint
from modules.environments.models import OdooEnvironment
from modules.load_testing.models import TestConfiguration
from modules.load_testing.services.allocation import allocate_users
from modules.load_testing.services.ingestion import MetricsIngestor, percentile
from modules.load_testing.services.manifest import build_manifest
from modules.test_execution.models import ExecutionStatus, TestExecution
from modules.test_execution.services.executions import create_execution, start_execution, stop_execution
from modules.test_scenarios.models import ScenarioStep, TestScenario
from modules.test_users.services.users import create_test_user
from modules.user_groups.services.groups import create_group

User = get_user_model()
STRONG = "Engineer#2026x"


def make_scenario(env, module="HRMS"):
    scenario = TestScenario.objects.create(name="Pilot Flow", environment=env, module=module)
    ScenarioStep.objects.create(
        scenario=scenario, order=1, step_name="Login", custom_path="/api/v1/hrms/auth/login",
        method="POST", payload_template={"employee_code": "{{employee_code}}", "password": "{{password}}"})
    ScenarioStep.objects.create(
        scenario=scenario, order=2, step_name="Balance", custom_path="/api/v1/hrms/leaves/balance", method="GET")
    return scenario


class AllocationManifestTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        self.u1 = create_test_user(None, self.env, employee_code="ANM001", password="pass-one-12")
        self.u2 = create_test_user(None, self.env, employee_code="ANM002", password="pass-two-12")
        self.group = create_group(None, self.env, name="G300", user_ids=[self.u1.pk, self.u2.pk])
        self.scenario = make_scenario(self.env)
        self.config = TestConfiguration.objects.create(
            name="Pilot 20", environment=self.env, scenario=self.scenario, user_count=2,
            spawn_rate=5, duration_seconds=60)
        self.config.user_groups.set([self.group])

    def test_allocation_distinct_and_insufficient_rejected(self):
        users = allocate_users(self.config)
        self.assertEqual([u.employee_code for u in users], ["ANM001", "ANM002"])
        self.config.user_count = 3
        self.config.save()
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            allocate_users(self.config)

    def test_manifest_has_distinct_credentials_and_steps(self):
        manifest = build_manifest(self.config, allocate_users(self.config))
        self.assertEqual([u["employee_code"] for u in manifest["users"]], ["ANM001", "ANM002"])
        self.assertEqual(manifest["users"][0]["password"], "pass-one-12")
        self.assertEqual(manifest["users"][1]["password"], "pass-two-12")
        self.assertEqual(manifest["auth"]["login_path"], "/api/v1/hrms/auth/login")
        self.assertEqual(len(manifest["steps"]), 2)
        self.assertEqual(manifest["user_class"], "hrms_employee")

    def test_locustfile_registers_tasks_with_manifest(self):
        """Locust 2.48 `--list` prints user class names only; verify task
        registration directly by loading the locustfile in a subprocess."""
        manifest = build_manifest(self.config, allocate_users(self.config))
        locustfile = Path(__file__).resolve().parent.parent / "locustfiles" / "runtime_locustfile.py"
        checker = (
            "import locust\n"  # import first: avoids a runpy/urllib3 ssl-context quirk on py3.12
            "import runpy, sys\n"
            "ns = runpy.run_path(sys.argv[1], run_name='locustfile_under_test')\n"
            "from locust import HttpUser\n"
            "found = []\n"
            "for v in ns.values():\n"
            "    if isinstance(v, type) and issubclass(v, HttpUser) and not getattr(v, 'abstract', False):\n"
            "        found.append((v.__name__, [getattr(t, '__name__', str(t)) for t in getattr(v, 'tasks', [])]))\n"
            "print('CLASSES:', found)\n"
            "assert len(found) == 1 and found[0][0] == 'HRMSEmployeeUser', found\n"
            "assert found[0][1] == ['_run_sequence'], found\n"
            "print('TASKCHECK_OK')\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            manifest_path = Path(tmp) / "manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            env = {**os.environ, "LOCUST_RUN_MANIFEST": str(manifest_path),
                   "LOCUST_EVENTS_FILE": str(Path(tmp) / "events.jsonl")}
            proc = subprocess.run(
                [sys.executable, "-c", checker, str(locustfile)],
                capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(proc.returncode, 0, (proc.stdout + proc.stderr)[-2000:])
        self.assertIn("TASKCHECK_OK", proc.stdout)


class IngestionTests(TestCase):
    def setUp(self):
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        self.execution = TestExecution.objects.create(
            planned_users=3, config_snapshot={"environment_id": str(self.env.pk), "user_count": 3})

    def test_percentile_math(self):
        values = list(range(1, 101))  # 1..100
        self.assertAlmostEqual(percentile(values, 50), 50.5)
        self.assertAlmostEqual(percentile(values, 95), 95.05)
        self.assertAlmostEqual(percentile(values, 99), 99.01)

    def test_ingest_events_buckets_and_results(self):
        base = datetime(2026, 12, 9, 10, 0, 0, tzinfo=timezone.utc)
        events = []
        for code, pw_ok in (("ANM001", True), ("ANM002", True), ("ANM003", False)):
            events.append({"ts": base.isoformat(), "step": "login", "user_code": code,
                           "method": "POST", "path_label": "/api/v1/hrms/auth/login", "module": "Auth",
                           "status": 200 if pw_ok else 401, "latency_ms": 120.0, "ok": pw_ok,
                           "error_kind": "ok" if pw_ok else "auth"})
        for i in range(100):  # latencies 10..109 ms
            events.append({"ts": (base + timedelta(seconds=7)).isoformat(), "step": "Balance",
                           "user_code": "ANM001", "method": "GET",
                           "path_label": "/api/v1/hrms/leaves/balance", "module": "Leave",
                           "status": 200, "latency_ms": float(10 + i), "ok": True, "error_kind": "ok"})
        events.append({"ts": (base + timedelta(seconds=8)).isoformat(), "step": "Balance",
                       "user_code": "ANM001", "method": "GET",
                       "path_label": "/api/v1/hrms/leaves/balance", "module": "Leave",
                       "status": None, "latency_ms": 10000.0, "ok": False, "error_kind": "timeout"})
        with tempfile.TemporaryDirectory() as tmp:
            events_path = Path(tmp) / "events.jsonl"
            events_path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
            ingestor = MetricsIngestor(self.execution, {})
            self.assertEqual(ingestor.ingest_available(events_path), len(events))
            summary = ingestor.finalize(finished_at=dj_tz.now())
        self.assertEqual(summary["spawned"], 3)
        self.assertEqual(summary["authenticated"], 2)
        self.assertEqual(summary["login_failures"], 1)
        api_result = self.execution.api_results.get(path_label="/api/v1/hrms/leaves/balance")
        # timeouts excluded from latency stats: 100 completed responses (10..109 ms)
        self.assertEqual(api_result.requests, 101)
        self.assertEqual(api_result.timeouts, 1)
        self.assertAlmostEqual(api_result.p50_ms, 59.5, places=1)
        self.assertAlmostEqual(api_result.p95_ms, 104.05, places=1)
        user_result = self.execution.user_results.get(employee_code="ANM003")
        self.assertFalse(user_result.login_ok)
        self.assertEqual(user_result.login_error_kind, "auth")
        overall = self.execution.metrics.filter(endpoint__isnull=True, path_label="")
        self.assertEqual(overall.count(), 2)  # two 5s buckets


class ExecutionLifecycleTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")
        self.u1 = create_test_user(None, self.env, employee_code="ANM001", password="pass-one-12")
        self.u2 = create_test_user(None, self.env, employee_code="ANM002", password="pass-two-12")
        self.group = create_group(None, self.env, name="G", user_ids=[self.u1.pk, self.u2.pk])
        self.scenario = make_scenario(self.env)
        self.config = TestConfiguration.objects.create(
            name="Pilot", environment=self.env, scenario=self.scenario, user_count=2,
            spawn_rate=2, duration_seconds=30)
        self.config.user_groups.set([self.group])
        self.admin = User.objects.create_user(
            "admin1", password=STRONG, role=Role.objects.get(slug="admin"))

    def test_start_with_mocked_launch_then_stop_orphan_finalizes(self):
        execution = create_execution(self.admin, self.config)
        self.assertEqual(execution.status, ExecutionStatus.DRAFT)
        with mock.patch("modules.test_execution.services.executions.launch_execution", return_value=True):
            started = start_execution(self.admin, execution)
        self.assertEqual(started.status, ExecutionStatus.QUEUED)
        # Simulate a running execution whose supervisor vanished (restart): stop finalizes it.
        started.status = ExecutionStatus.RUNNING
        started.save(update_fields=["status"])
        stopped = stop_execution(self.admin, started)
        self.assertEqual(stopped.status, ExecutionStatus.CANCELLED)

    def test_start_rejected_when_pool_too_small(self):
        self.config.user_count = 50
        self.config.save()
        execution = create_execution(self.admin, self.config)
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            start_execution(self.admin, execution)

    def test_production_gate_requires_confirmation(self):
        prod_env = OdooEnvironment.objects.create(
            name="Prod", base_url="https://prod.odoo.sh", env_type="Production")
        scenario = make_scenario(prod_env)
        prod_user = create_test_user(None, prod_env, employee_code="ANM001", password="pass-one-12")
        group = create_group(None, prod_env, name="ProdG", user_ids=[prod_user.pk])
        config = TestConfiguration.objects.create(
            name="ProdPilot", environment=prod_env, scenario=scenario, user_count=1,
            spawn_rate=1, duration_seconds=30)
        config.user_groups.set([group])
        execution = create_execution(self.admin, config)
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError) as ctx:
            start_execution(self.admin, execution)
        self.assertIn("confirm_production_writes", ctx.exception.message_dict)
        with mock.patch("modules.test_execution.services.executions.launch_execution", return_value=True):
            started = start_execution(self.admin, execution, confirm_production_writes=True)
        self.assertEqual(started.status, ExecutionStatus.QUEUED)

    def test_live_api_shape(self):
        from modules.load_testing.models import PerformanceMetric, SystemMetric

        execution = create_execution(self.admin, self.config)
        bucket = dj_tz.now()
        PerformanceMetric.objects.create(
            execution=execution, bucket_start=bucket, requests=20, errors=1, timeouts=0,
            sum_ms=2000.0, min_ms=50.0, max_ms=300.0, login_success=2, login_failures=0)
        PerformanceMetric.objects.create(
            execution=execution, bucket_start=bucket, path_label="/api/v1/hrms/leaves/balance",
            method="GET", module="Leave", requests=20, errors=1, timeouts=0,
            sum_ms=2000.0, min_ms=50.0, max_ms=300.0)
        SystemMetric.objects.create(execution=execution, bucket_start=bucket, cpu_percent=42.0, memory_mb=300.0)
        viewer = User.objects.create_user(
            "mgr", password=STRONG, role=Role.objects.get(slug="pt_manager"))
        self.client.force_login(viewer)
        resp = self.client.get(reverse("api-monitoring-live", args=[execution.pk]))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()["data"]
        self.assertEqual(len(data["series"]), 1)
        self.assertEqual(data["series"][0]["rps"], 4.0)
        self.assertEqual(data["series_by_module"]["Leave"][0]["requests"], 20)
        self.assertEqual(data["runner"]["cpu_percent"], 42.0)

    def test_purge_old_runs_command(self):
        from django.conf import settings as dj_settings

        root = Path(dj_settings.BASE_DIR) / "media" / "locust_runs" / "old-test-run"
        root.mkdir(parents=True, exist_ok=True)
        (root / "events.jsonl").write_text("{}\n", encoding="utf-8")
        old = dj_tz.now().timestamp() - 30 * 86400
        os.utime(root, (old, old))
        call_command("purge_old_runs", days=7, verbosity=0)
        self.assertFalse(root.exists())
