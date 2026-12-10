from modules.test_execution.models import EmployeeActionRun

run = EmployeeActionRun.objects.filter(pk__startswith='059197d7').first() \
    or EmployeeActionRun.objects.filter(action='permission').order_by('-created_at').first()
print(f"RUN {run.pk} action={run.action} status={run.status} total={run.total_count} "
      f"success={run.success_count} login_ok={run.login_success_count} reason={run.parameters.get('reason')!r}")
from collections import Counter
kinds = Counter(r.error_kind for r in run.results.all())
print("error kinds:", dict(kinds))
for r in run.results.filter(action_ok=True)[:5]:
    print(f"  OK {r.employee_code} record={r.odoo_record_id} state={r.odoo_state} ms={r.latency_ms}")
for r in run.results.filter(action_ok=False)[:5]:
    print(f"  FAIL {r.employee_code} kind={r.error_kind} msg={(r.error_message or '')[:90]!r} login_ok={r.login_ok}")
print("\nSession states now:")
from modules.test_users.models import TestUser
print(dict(Counter(TestUser.objects.values_list('session_status', flat=True))))
