"""Generated test reports (files under media/reports/)."""
from django.db import models

from modules.core.models import TimeStampedUUIDModel
from modules.test_execution.models import TestExecution

REPORT_TYPES = [
    ("execution_summary", "Execution Summary"),
    ("api_wise", "API-wise Performance"),
    ("user_wise", "User-wise Results"),
    ("module_wise", "Module-wise Summary"),
    ("hrms", "HRMS Report"),
    ("manufacturing", "Manufacturing Report"),
    ("error_failure", "Error / Failure Report"),
    ("comparison", "Comparison Report"),
]
FORMATS = [("pdf", "PDF"), ("xlsx", "Excel"), ("csv", "CSV")]


class TestReport(TimeStampedUUIDModel):
    execution = models.ForeignKey(TestExecution, null=True, blank=True, on_delete=models.CASCADE,
                                  related_name="reports", db_index=True,
                                  help_text="Primary execution (null for comparisons).")
    report_type = models.CharField(max_length=40, choices=REPORT_TYPES, db_index=True)
    format = models.CharField(max_length=10, choices=FORMATS)
    title = models.CharField(max_length=250, blank=True)
    parameters = models.JSONField(default=dict, blank=True,
                                   help_text="e.g. comparison execution ids in order.")
    file_path = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=20, choices=[("generated", "Generated"), ("failed", "Failed")],
                              default="generated", db_index=True)
    error_message = models.TextField(blank=True)
    generated_by = models.ForeignKey("accounts.ApplicationUser", null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name="generated_reports")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_report_type_display()} ({self.format}) [{self.status}]"

    @property
    def filename(self):
        return self.file_path.rsplit("/", 1)[-1] if self.file_path else ""
