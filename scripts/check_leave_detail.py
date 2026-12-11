from modules.test_execution.models import EmployeeActionRun

run = EmployeeActionRun.objects.filter(action='leave').order_by('-created_at').first()
for r in run.results.all():
    print(f"RUN {run.pk} env={run.environment.name} employee={r.employee_code}")
    print("  details:", r.details)
    print("  error_message:", r.error_message)
