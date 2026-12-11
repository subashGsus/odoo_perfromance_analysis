from modules.test_execution.models import EmployeeActionRun

for run in EmployeeActionRun.objects.order_by('-created_at')[:3]:
    reason = (run.parameters or {}).get('reason')
    print(f'run {str(run.pk)[:8]} action={run.action} status={run.status} total={run.total_count} '
          f'success={run.success_count} login_ok={run.login_success_count} reason={reason!r}')
    for r in run.results.all()[:5]:
        print(f'  {r.employee_code}: login={r.login_ok} action={r.action_ok} HTTP={r.http_status} '
              f'record={r.odoo_record_id or "-"} state={r.odoo_state or "-"} total_ms={r.latency_ms} '
              f'err={r.error_kind} {(r.error_message or "")[:80]}')
