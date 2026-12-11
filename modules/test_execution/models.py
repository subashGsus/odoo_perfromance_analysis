"""Test execution lifecycle + logs + schedules."""
from django.db import models

from modules.core.models import TimeStampedUUIDModel
from modules.load_testing.models import TestConfiguration


class ExecutionStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SCHEDULED = "scheduled", "Scheduled"
    QUEUED = "queued", "Queued"
    INITIALIZING = "initializing", "Initializing"
    RUNNING = "running", "Running"
    PAUSED = "paused", "Paused"
    STOPPING = "stopping", "Stopping"
    COMPLETED = "completed", "Completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings", "Completed with warnings"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"


class TestExecution(TimeStampedUUIDModel):
    configuration = models.ForeignKey(TestConfiguration, null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name="executions")
    # Snapshot of everything needed to reproduce/audit this run (no credentials).
    config_snapshot = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=30, choices=ExecutionStatus.choices,
                              default=ExecutionStatus.DRAFT, db_index=True)
    planned_users = models.PositiveIntegerField(default=0)
    spawned_users = models.PositiveIntegerField(default=0)
    authenticated_users = models.PositiveIntegerField(default=0)
    login_success = models.PositiveIntegerField(default=0)
    login_failures = models.PositiveIntegerField(default=0)
    total_requests = models.PositiveIntegerField(default=0)
    total_errors = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    stop_requested_at = models.DateTimeField(null=True, blank=True)
    locust_pid = models.IntegerField(null=True, blank=True)
    run_dir = models.CharField(max_length=500, blank=True)
    error_message = models.TextField(blank=True)
    created_by = models.ForeignKey("accounts.ApplicationUser", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="executions")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"])]

    def __str__(self):
        return f"Execution {str(self.pk)[:8]} [{self.status}]"

    @property
    def is_active_run(self):
        return self.status in (ExecutionStatus.QUEUED, ExecutionStatus.INITIALIZING,
                               ExecutionStatus.RUNNING, ExecutionStatus.PAUSED, ExecutionStatus.STOPPING)


class TestExecutionLog(TimeStampedUUIDModel):
    execution = models.ForeignKey(TestExecution, on_delete=models.CASCADE,
                                  related_name="logs", db_index=True)
    level = models.CharField(max_length=20, default="info", db_index=True)
    message = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["id"]


class EmployeeActionRun(TimeStampedUUIDModel):
    """One interactive console batch: selected employees × one action
    (login / expense / leave / permission / onduty), each employee logged
    in with their OWN id+password and matched against Odoo."""
    ACTION_CHOICES = [
        ("login", "Login"), ("logout", "Logout"), ("expense", "Expense"), ("leave", "Leave"),
        ("permission", "Permission"), ("onduty", "On Duty"),
        ("manufacturing_mo", "Manufacturing — MO List"), ("manufacturing_wo", "Manufacturing — Work Orders"),
        ("manufacturing_bom", "Manufacturing — BOM List"), ("manufacturing_stock", "Manufacturing — Stock"),
    ]
    environment = models.ForeignKey("environments.OdooEnvironment", on_delete=models.PROTECT,
                                    related_name="employee_action_runs", db_index=True)
    action = models.CharField(max_length=30, choices=ACTION_CHOICES, db_index=True)
    parameters = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=[
        ("running", "Running"), ("completed", "Completed"), ("failed", "Failed")],
        default="running", db_index=True)
    total_count = models.PositiveIntegerField(default=0)
    success_count = models.PositiveIntegerField(default=0)
    failure_count = models.PositiveIntegerField(default=0)
    login_success_count = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    refresh_started_at = models.DateTimeField(null=True, blank=True)
    refresh_finished_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey("accounts.ApplicationUser", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="employee_action_runs")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} run {str(self.pk)[:8]} [{self.status}]"


class EmployeeActionResult(TimeStampedUUIDModel):
    """Per-employee log of one console action: when sent, when Odoo responded,
    latency, login match, created record id/state, fields evidence, error."""
    run = models.ForeignKey(EmployeeActionRun, on_delete=models.CASCADE,
                            related_name="results", db_index=True)
    test_user = models.ForeignKey("test_users.TestUser", null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name="console_results")
    employee_code = models.CharField(max_length=100, db_index=True)
    odoo_employee_name = models.CharField(max_length=200, blank=True)
    login_ok = models.BooleanField(default=False, db_index=True)
    login_latency_ms = models.FloatField(null=True, blank=True)
    action_ok = models.BooleanField(default=False, db_index=True)
    http_status = models.IntegerField(null=True, blank=True)
    latency_ms = models.FloatField(null=True, blank=True, help_text="Total incl. login.")
    action_latency_ms = models.FloatField(null=True, blank=True, help_text="Action call only (excl. login).")
    odoo_record_id = models.CharField(max_length=100, blank=True, db_index=True)
    odoo_state = models.CharField(max_length=100, blank=True,
                                  help_text="State returned by Odoo at apply time, then refreshed after HR action.")
    status_checked_at = models.DateTimeField(null=True, blank=True)
    error_kind = models.CharField(max_length=50, blank=True)
    error_message = models.TextField(blank=True)
    request_sent_at = models.DateTimeField(null=True, blank=True)
    response_at = models.DateTimeField(null=True, blank=True)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["employee_code"]
        indexes = [models.Index(fields=["run", "action_ok"])]

    def __str__(self):
        return f"{self.employee_code} {self.run.action} ok={self.action_ok}"


class TestSchedule(TimeStampedUUIDModel):
    """Interval schedule: every N minutes create+start an execution from a configuration.

    Evaluated by load_testing.tasks.run_due_schedules (Celery beat in prod;
    `manage.py run_due_schedules` manually/for Windows dev cron).
    """
    configuration = models.ForeignKey(TestConfiguration, on_delete=models.CASCADE,
                                      related_name="schedules")
    interval_minutes = models.PositiveIntegerField(default=60)
    next_run_at = models.DateTimeField(db_index=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["next_run_at"]

    def __str__(self):
        return f"Schedule {self.configuration.name} every {self.interval_minutes}m"
