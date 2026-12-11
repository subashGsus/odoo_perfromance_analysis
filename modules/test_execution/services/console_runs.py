"""Create console runs + launch (kept separate so views stay thin)."""
from django.utils import timezone

from modules.audit_logs.services.audit import record_audit
from modules.test_execution.models import EmployeeActionRun
from modules.test_execution.services.console import launch_run


def create_and_launch_run(actor, environment, action, users, parameters, request=None):
    params = dict(parameters or {})
    params["employee_codes"] = [u.employee_code for u in users]
    run = EmployeeActionRun.objects.create(
        environment=environment, action=action, parameters=params,
        status="running", total_count=len(users), started_at=timezone.now(), created_by=actor)
    # transient selection for the in-process thread (DB fallback uses codes above)
    run._selected_users = list(users)
    record_audit(actor, "employee_console.run_created", "test_execution.EmployeeActionRun", run.pk,
                 f"Console {action} for {len(users)} employee(s) in {environment.name}",
                 metadata={"parameters": {k: v for k, v in params.items() if k != "employee_codes"}},
                 request=request)
    launch_run(run.pk)
    return run
