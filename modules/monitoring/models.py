"""Bottleneck analysis findings (PerformanceIssue).

Each issue separates MEASURED evidence (numbers from execution results)
from a labelled POSSIBLE CAUSE (hypothesis) + recommendation. The platform
never presents an internal Odoo cause as fact — only client-measured data.
"""
from django.db import models

from modules.core.models import TimeStampedUUIDModel


class Severity(models.TextChoices):
    INFO = "info", "Info"
    WARNING = "warning", "Warning"
    CRITICAL = "critical", "Critical"


class PerformanceIssue(TimeStampedUUIDModel):
    execution = models.ForeignKey("test_execution.TestExecution", on_delete=models.CASCADE,
                                  related_name="issues", db_index=True)
    rule = models.CharField(max_length=80, db_index=True)
    severity = models.CharField(max_length=20, choices=Severity.choices, default=Severity.WARNING, db_index=True)
    title = models.CharField(max_length=250)
    endpoint_label = models.CharField(max_length=600, blank=True, db_index=True)
    module = models.CharField(max_length=60, blank=True, db_index=True)
    evidence = models.JSONField(default=dict, blank=True)
    possible_cause = models.TextField(blank=True, help_text="Hypothesis only — never measured fact.")
    recommendation = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["execution", "rule", "endpoint_label"],
                                               name="unique_issue_per_execution_rule_endpoint")]

    def __str__(self):
        return f"[{self.severity}] {self.title}"
