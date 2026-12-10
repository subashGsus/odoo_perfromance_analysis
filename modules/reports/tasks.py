"""Celery wrapper for report generation (API generates synchronously by default;
this task exists for large comparisons on the production worker)."""
from celery import shared_task

from modules.reports.services.generator import generate_report


@shared_task(name="reports.generate_report")
def generate_report_task(actor_id, execution_id=None, execution_ids=None, report_type="execution_summary",
                         format="xlsx", title=""):
    from django.contrib.auth import get_user_model

    from modules.test_execution.models import TestExecution

    actor = get_user_model().objects.filter(pk=actor_id).first()
    execution = TestExecution.objects.filter(pk=execution_id).first() if execution_id else None
    report = generate_report(actor, execution=execution, execution_ids=execution_ids,
                             report_type=report_type, format=format, title=title)
    return str(report.pk)
