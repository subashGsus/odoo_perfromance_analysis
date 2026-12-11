"""Execution lifecycle service: create (snapshot) → start (guards+allocate+launch) → stop."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from modules.audit_logs.services.audit import record_audit
from modules.load_testing.services.supervisor import (
    finalize_orphaned_execution,
    is_supervised,
    launch_execution,
    request_pause,
    request_resume,
    request_stop,
)
from modules.test_execution.models import ExecutionStatus, TestExecution, TestExecutionLog

ACTIVE_STATUSES = (ExecutionStatus.QUEUED, ExecutionStatus.INITIALIZING,
                   ExecutionStatus.RUNNING, ExecutionStatus.PAUSED, ExecutionStatus.STOPPING)


def _log(execution, level, message, metadata=None):
    return TestExecutionLog.objects.create(
        execution=execution, level=level, message=str(message)[:5000], metadata=metadata or {})


def build_snapshot(configuration):
    scenario = configuration.scenario
    return {
        "configuration_id": str(configuration.pk),
        "configuration_name": configuration.name,
        "environment_id": str(configuration.environment_id),
        "environment_name": configuration.environment.name,
        "environment_type": configuration.environment.env_type,
        "base_url_host": configuration.environment.base_url,
        "scenario_id": str(scenario.pk) if scenario else None,
        "scenario_name": scenario.name if scenario else "",
        "execution_type": scenario.execution_type if scenario else "sequential",
        "user_groups": [{"id": str(g.pk), "name": g.name}
                        for g in configuration.user_groups.all().order_by("name")],
        "user_count": configuration.user_count,
        "spawn_rate": configuration.spawn_rate,
        "duration_seconds": configuration.duration_seconds,
        "think_time_min": configuration.think_time_min,
        "think_time_max": configuration.think_time_max,
        "timeout_seconds": configuration.timeout_seconds,
        "locustfile": configuration.locustfile,
    }


@transaction.atomic
def create_execution(actor, configuration, request=None):
    execution = TestExecution.objects.create(
        configuration=configuration, config_snapshot=build_snapshot(configuration),
        status=ExecutionStatus.DRAFT, planned_users=configuration.user_count, created_by=actor)
    _log(execution, "info", f"Execution created from configuration '{configuration.name}' "
                            f"({configuration.user_count} VU, spawn {configuration.spawn_rate}/s, "
                            f"{configuration.duration_seconds}s).")
    record_audit(actor, "execution.created", "test_execution.TestExecution", execution.pk,
                 f"Created execution for '{configuration.name}'", request=request)
    return execution


def validate_configuration(configuration):
    limits = settings.PLATFORM_LIMITS
    if not configuration.is_active:
        raise ValidationError({"configuration": ["Configuration is inactive."]})
    if not configuration.environment.is_active or configuration.environment.is_deleted:
        raise ValidationError({"configuration": ["Environment is inactive."]})
    if configuration.user_count < 1 or configuration.user_count > limits["max_test_users"]:
        raise ValidationError({"user_count": [f"user_count must be 1..{limits['max_test_users']}."]})
    if configuration.duration_seconds < 1 or configuration.duration_seconds > limits["max_duration_seconds"]:
        raise ValidationError({"duration_seconds": [f"duration must be 1..{limits['max_duration_seconds']}s."]})
    if configuration.spawn_rate < 1:
        raise ValidationError({"spawn_rate": ["spawn_rate must be >= 1."]})
    if configuration.think_time_max < configuration.think_time_min:
        raise ValidationError({"think_time_max": ["think_time_max must be >= think_time_min."]})
    scenario = configuration.scenario
    if scenario is not None:
        if not scenario.is_active:
            raise ValidationError({"scenario": ["Scenario is inactive."]})
        if scenario.environment_id and scenario.environment_id != configuration.environment_id:
            raise ValidationError({"scenario": ["Scenario belongs to a different environment."]})
        if not scenario.steps.filter(enabled=True, is_deleted=False).exists():
            raise ValidationError({"scenario": ["Scenario has no enabled steps."]})


def start_execution(actor, execution, *, confirm_production_writes=False, request=None):
    if execution.status not in (ExecutionStatus.DRAFT, ExecutionStatus.SCHEDULED):
        raise ValidationError({"status": [f"Execution in status '{execution.status}' cannot be started."]})
    configuration = execution.configuration
    if configuration is None:
        raise ValidationError({"configuration": ["Execution has no configuration."]})
    validate_configuration(configuration)

    environment = configuration.environment
    if environment.is_production and not settings.PLATFORM_LIMITS["allow_production_writes"] \
            and not confirm_production_writes:
        raise ValidationError({"confirm_production_writes": [
            "Production environment: execution blocked. Tick the explicit production confirmation "
            "(ALLOW_PRODUCTION_WRITES is false by default)."]})

    active_count = TestExecution.objects.filter(status__in=ACTIVE_STATUSES).exclude(pk=execution.pk).count()
    if active_count >= settings.PLATFORM_LIMITS["max_concurrent_executions"]:
        raise ValidationError({"status": [
            f"Already {active_count} active execution(s); limit is "
            f"{settings.PLATFORM_LIMITS['max_concurrent_executions']}."]})

    # Fail fast on allocation/auth problems before marking queued.
    from modules.load_testing.services.allocation import allocate_users
    from modules.load_testing.services.manifest import build_manifest

    users = allocate_users(configuration)
    build_manifest(configuration, users)  # validation only; supervisor rebuilds for the run

    execution.status = ExecutionStatus.QUEUED
    execution.save(update_fields=["status", "updated_at"])
    _log(execution, "info", f"Start requested by {getattr(actor, 'username', 'system')}: "
                            f"allocated {len(users)} distinct identities "
                            f"({users[0].employee_code}..{users[-1].employee_code}).")
    record_audit(actor, "execution.started", "test_execution.TestExecution", execution.pk,
                 f"Started execution ({len(users)} VU)", request=request)
    launch_execution(execution.pk)
    execution.refresh_from_db()
    return execution


def pause_execution(actor, execution, request=None):
    if execution.status != ExecutionStatus.RUNNING:
        raise ValidationError({"status": [f"Only a running execution can be paused (current: {execution.status})."]})
    if not request_pause(execution.pk):
        raise ValidationError({"status": ["No live Locust process to pause."]})
    execution.status = ExecutionStatus.PAUSED
    execution.save(update_fields=["status", "updated_at"])
    _log(execution, "warning", f"Paused by {getattr(actor, 'username', 'system')} — Locust process SIGSTOP.")
    record_audit(actor, "execution.paused", "test_execution.TestExecution", execution.pk,
                 "Execution paused", request=request)
    return execution


def resume_execution(actor, execution, request=None):
    if execution.status != ExecutionStatus.PAUSED:
        raise ValidationError({"status": [f"Only a paused execution can be resumed (current: {execution.status})."]})
    if not request_resume(execution.pk):
        raise ValidationError({"status": ["No live Locust process to resume."]})
    execution.status = ExecutionStatus.RUNNING
    execution.save(update_fields=["status", "updated_at"])
    _log(execution, "info", f"Resumed by {getattr(actor, 'username', 'system')} — Locust process SIGCONT.")
    record_audit(actor, "execution.resumed", "test_execution.TestExecution", execution.pk,
                 "Execution resumed", request=request)
    return execution


def stop_execution(actor, execution, request=None):
    if execution.status not in ACTIVE_STATUSES:
        raise ValidationError({"status": [f"Execution in status '{execution.status}' is not running."]})
    execution.status = ExecutionStatus.STOPPING
    execution.stop_requested_at = timezone.now()
    execution.save(update_fields=["status", "stop_requested_at", "updated_at"])
    _log(execution, "warning", f"Stop requested by {getattr(actor, 'username', 'system')}.")
    record_audit(actor, "execution.stop_requested", "test_execution.TestExecution", execution.pk,
                 "Stop requested", request=request)
    signalled = request_stop(execution.pk)
    if not signalled and not is_supervised(execution.pk):
        # Supervisor gone (platform restarted mid-run): finalize from remaining events.
        _log(execution, "warning", "No live supervisor found — finalizing from event file.")
        finalize_orphaned_execution(execution)
    execution.refresh_from_db()
    return execution
