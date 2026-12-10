"""Read-side queries for reports."""
from .models import TestReport


def list_reports(execution_id=None, report_type="", format=""):
    qs = TestReport.objects.select_related("execution", "generated_by").all()
    if execution_id:
        qs = qs.filter(execution_id=execution_id)
    if report_type:
        qs = qs.filter(report_type=report_type)
    if format:
        qs = qs.filter(format=format)
    return qs.order_by("-created_at")
