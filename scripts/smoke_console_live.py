#!/usr/bin/env python3
"""Live Employee Console flow (via manage.py shell exec):
Login Test (ANM001+ANM002) -> Expense apply (only logged-in succeed) -> Refresh HR status -> Logout.
Env: CONSOLE_REASON (default 'UI console live test')
"""
import os

from django.utils import timezone

from modules.environments.models import OdooEnvironment
from modules.test_execution.models import EmployeeActionRun
from modules.test_execution.services.console import execute_run, refresh_run_statuses
from modules.test_users.models import TestUser

env = OdooEnvironment.objects.get(name="Local Odoo")
codes = ["ANM001", "ANM002"]
reason = os.environ.get("CONSOLE_REASON", "UI console live test")


def do_run(action, **params):
    run = EmployeeActionRun.objects.create(
        environment=env, action=action, parameters={"employee_codes": codes, **params},
        status="running", started_at=timezone.now(), total_count=len(codes))
    execute_run(run.pk, workers=2)
    run.refresh_from_db()
    print(f"[{action}] status={run.status} success={run.success_count} login_ok={run.login_success_count}")
    for r in run.results.all():
        print(f"  {r.employee_code}: login={r.login_ok} action={r.action_ok} HTTP={r.http_status} "
              f"record={r.odoo_record_id or '-'} state={r.odoo_state or '-'} ms={r.latency_ms} "
              f"kind={r.error_kind} {(r.error_message or '')[:100]}")
    return run


print("== Step 1: Login Test ==")
do_run("login")
for u in TestUser.objects.filter(environment=env, employee_code__in=codes):
    print(f"  session {u.employee_code}: {u.session_status}")

print("== Step 2: Expense apply (login aana mattum) ==")
expense_run = do_run("expense", reason=reason, amount="100")

print("== Step 3: Refresh HR status from Odoo ==")
refresh_run_statuses(expense_run, workers=2)
for r in expense_run.results.all():
    print(f"  {r.employee_code}: odoo_state={r.odoo_state or '-'} checked={r.status_checked_at}")

print("== Step 4: Logout ANM002 ==")
logout_run = EmployeeActionRun.objects.create(
    environment=env, action="logout", parameters={"employee_codes": ["ANM002"]},
    status="running", started_at=timezone.now(), total_count=1)
execute_run(logout_run.pk, workers=1)
u2 = TestUser.objects.get(environment=env, employee_code="ANM002")
print(f"  ANM002 session after logout: {u2.session_status}")
print("CONSOLE SMOKE DONE")
