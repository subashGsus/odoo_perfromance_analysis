"""Load-testing configuration + measured results.

Storage strategy (architecture §6): raw per-request events live in the
runner's JSONL file (retention-purged); PostgreSQL holds only time-bucketed
aggregates (PerformanceMetric) and final per-user/per-API summaries with
exact percentiles. This keeps the platform DB bounded regardless of VU count.
"""
from django.db import models

from modules.core.models import TimeStampedUUIDModel
from modules.environments.models import OdooEnvironment
from modules.test_scenarios.models import TestScenario
from modules.test_users.models import TestUser
from modules.user_groups.models import TestUserGroup


class TestConfiguration(TimeStampedUUIDModel):
    name = models.CharField(max_length=200, db_index=True)
    environment = models.ForeignKey(OdooEnvironment, on_delete=models.PROTECT,
                                    related_name="test_configurations", db_index=True)
    scenario = models.ForeignKey(TestScenario, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="test_configurations")
    user_groups = models.ManyToManyField(TestUserGroup, related_name="test_configurations", blank=True)
    user_count = models.PositiveIntegerField(default=20)
    spawn_rate = models.PositiveIntegerField(default=5, help_text="Virtual users spawned per second.")
    duration_seconds = models.PositiveIntegerField(default=300)
    think_time_min = models.FloatField(default=1.0)
    think_time_max = models.FloatField(default=3.0)
    timeout_seconds = models.FloatField(default=10.0)
    auth_type_override = models.CharField(max_length=50, blank=True,
                                          help_text="Blank = scenario/environment default.")
    locustfile = models.CharField(max_length=100, default="hrms",
                                  choices=[("hrms", "HRMS (employee token)"),
                                           ("manufacturing", "Manufacturing (web session)"),
                                           ("mixed", "Mixed")])
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey("accounts.ApplicationUser", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="test_configurations")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["environment", "is_active"])]

    def __str__(self):
        return f"{self.name} ({self.user_count} VU)"


class PerformanceMetric(TimeStampedUUIDModel):
    """5-second bucket aggregates. endpoint=null + path_label='' is the overall row."""
    execution = models.ForeignKey("test_execution.TestExecution", on_delete=models.CASCADE,
                                  related_name="metrics", db_index=True)
    bucket_start = models.DateTimeField(db_index=True)
    endpoint = models.ForeignKey("api_registry.APIEndpoint", null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="performance_metrics")
    path_label = models.CharField(max_length=500, blank=True)
    method = models.CharField(max_length=10, blank=True)
    module = models.CharField(max_length=60, blank=True, db_index=True)
    requests = models.PositiveIntegerField(default=0)
    errors = models.PositiveIntegerField(default=0)
    timeouts = models.PositiveIntegerField(default=0)
    sum_ms = models.FloatField(default=0.0)
    min_ms = models.FloatField(null=True, blank=True)
    max_ms = models.FloatField(null=True, blank=True)
    login_success = models.PositiveIntegerField(default=0)
    login_failures = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["bucket_start"]
        constraints = [models.UniqueConstraint(
            fields=["execution", "bucket_start", "endpoint", "path_label", "method"],
            name="unique_metric_bucket")]
        indexes = [models.Index(fields=["execution", "bucket_start"])]

    @property
    def avg_ms(self):
        return round(self.sum_ms / self.requests, 2) if self.requests else None

    @property
    def error_rate(self):
        return round((self.errors / self.requests) * 100, 2) if self.requests else 0.0


class SystemMetric(TimeStampedUUIDModel):
    """Runner-host sampled metrics (psutil) during an execution. Honestly labelled:
    this measures OUR runner host, never Odoo server internals."""
    execution = models.ForeignKey("test_execution.TestExecution", on_delete=models.CASCADE,
                                  related_name="system_metrics", db_index=True)
    bucket_start = models.DateTimeField(db_index=True)
    cpu_percent = models.FloatField(null=True, blank=True)
    memory_mb = models.FloatField(null=True, blank=True)
    source = models.CharField(max_length=50, default="locust_runner")

    class Meta:
        ordering = ["bucket_start"]


class UserExecutionResult(TimeStampedUUIDModel):
    execution = models.ForeignKey("test_execution.TestExecution", on_delete=models.CASCADE,
                                  related_name="user_results", db_index=True)
    test_user = models.ForeignKey(TestUser, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="execution_results")
    employee_code = models.CharField(max_length=100, db_index=True)
    login_ok = models.BooleanField(default=False, db_index=True)
    login_error_kind = models.CharField(max_length=50, blank=True)
    requests_count = models.PositiveIntegerField(default=0)
    errors_count = models.PositiveIntegerField(default=0)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["employee_code"]
        constraints = [models.UniqueConstraint(fields=["execution", "employee_code"],
                                               name="unique_user_result_per_execution")]


class APIExecutionResult(TimeStampedUUIDModel):
    execution = models.ForeignKey("test_execution.TestExecution", on_delete=models.CASCADE,
                                  related_name="api_results", db_index=True)
    endpoint = models.ForeignKey("api_registry.APIEndpoint", null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="execution_results")
    method = models.CharField(max_length=10, db_index=True)
    path_label = models.CharField(max_length=500, db_index=True)
    module = models.CharField(max_length=60, blank=True, db_index=True)
    requests = models.PositiveIntegerField(default=0)
    errors = models.PositiveIntegerField(default=0)
    timeouts = models.PositiveIntegerField(default=0)
    avg_ms = models.FloatField(null=True, blank=True)
    min_ms = models.FloatField(null=True, blank=True)
    max_ms = models.FloatField(null=True, blank=True)
    p50_ms = models.FloatField(null=True, blank=True)
    p90_ms = models.FloatField(null=True, blank=True)
    p95_ms = models.FloatField(null=True, blank=True)
    p99_ms = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["-requests"]
        constraints = [models.UniqueConstraint(fields=["execution", "method", "path_label"],
                                               name="unique_api_result_per_execution")]

    @property
    def error_rate(self):
        return round((self.errors / self.requests) * 100, 2) if self.requests else 0.0
