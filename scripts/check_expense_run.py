from collections import Counter

from modules.test_execution.models import EmployeeActionRun
from modules.test_users.models import TestUser

run = EmployeeActionRun.objects.filter(action='expense').order_by('-created_at').first()
print(f"RUN {run.pk} env={run.environment.name} status={run.status} total={run.total_count} "
      f"success={run.success_count} login_ok={run.login_success_count}")
print("error kinds:", dict(Counter(r.error_kind for r in run.results.all())))
for r in run.results.all()[:6]:
    print(f"  {r.employee_code}: login_ok={r.login_ok} action_ok={r.action_ok} HTTP={r.http_status} "
          f"kind={r.error_kind} state={r.odoo_state or '-'} msg={(r.error_message or '')[:80]}")
print("session states (odoo.sh env):",
      dict(Counter(TestUser.objects.filter(environment=run.environment).values_list('session_status', flat=True))))
print("session states (local env):",
      dict(Counter(TestUser.objects.exclude(environment=run.environment).values_list('session_status', flat=True))))
