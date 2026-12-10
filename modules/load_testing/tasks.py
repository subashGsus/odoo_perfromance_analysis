"""Celery tasks: execution launch + due schedules.

In production the API enqueues execute_test_execution and the supervisor
thread runs inside the worker. Locally (eager) the API launches directly.
run_due_schedules is wired to Celery beat every minute (see base settings).
"""
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from modules.load_testing.services.supervisor import launch_execution
from modules.test_execution.models import ExecutionStatus, TestExecution, TestSchedule
from modules.test_execution.services.executions import create_execution, start_execution


@shared_task(name="load_testing.execute_test_execution")
def execute_test_execution(execution_id):
    return launch_execution(execution_id)


@shared_task(name="load_testing.run_due_schedules")
def run_due_schedules():
    now = timezone.now()
    due = TestSchedule.objects.filter(is_active=True, is_deleted=False, next_run_at__lte=now)
    started = []
    for schedule in due.select_related("configuration"):
        config = schedule.configuration
        already_active = TestExecution.objects.filter(
            configuration=config, status__in=(ExecutionStatus.QUEUED, ExecutionStatus.INITIALIZING,
                                              ExecutionStatus.RUNNING, ExecutionStatus.STOPPING)).exists()
        if not already_active and config.is_active:
            execution = create_execution(None, config)
            try:
                start_execution(None, execution)
                started.append(str(execution.pk))
            except Exception:
                execution.status = ExecutionStatus.FAILED
                execution.save(update_fields=["status", "updated_at"])
        schedule.last_run_at = now
        schedule.next_run_at = now + timedelta(minutes=max(1, schedule.interval_minutes))
        schedule.save(update_fields=["last_run_at", "next_run_at", "updated_at"])
    return {"started": started, "due": due.count()}
