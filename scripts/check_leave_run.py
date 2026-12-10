from collections import Counter

from modules.test_execution.models import EmployeeActionRun

run = EmployeeActionRun.objects.filter(action='leave').order_by('-created_at').first()
print(f"RUN {run.pk} env={run.environment.name} status={run.status} total={run.total_count} "
      f"success={run.success_count} login_ok={run.login_success_count} reason={run.parameters.get('reason')!r}")
print("error kinds:", dict(Counter(r.error_kind for r in run.results.all())))
for r in run.results.all()[:6]:
    print(f"  {r.employee_code}: login={r.login_ok} action={r.action_ok} HTTP={r.http_status} "
          f"record={r.odoo_record_id or '-'} state={r.odoo_state or '-'} "
          f"kind={r.error_kind} msg={(r.error_message or '')[:110]}")
