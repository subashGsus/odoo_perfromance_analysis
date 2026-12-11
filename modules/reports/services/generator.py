"""Report generation service: build data → render file → persist TestReport row."""
import uuid
from pathlib import Path

from django.conf import settings

from modules.audit_logs.services.audit import record_audit
from modules.reports.models import TestReport
from modules.reports.services.data import build_comparison_data, build_execution_report_data
from modules.reports.services.renderers import RENDERERS

EXTENSIONS = {"xlsx": "xlsx", "csv": "csv", "pdf": "pdf"}


def _write_file(report, payload: bytes):
    rel_dir = Path("reports")
    abs_dir = Path(settings.MEDIA_ROOT) / rel_dir
    abs_dir.mkdir(parents=True, exist_ok=True)
    filename = f"report-{report.pk}.{EXTENSIONS[report.format]}"
    (abs_dir / filename).write_bytes(payload)
    return f"reports/{filename}"


def generate_report(actor, *, execution=None, execution_ids=None, report_type, format,
                    title="", request=None):
    if format not in RENDERERS:
        raise ValueError(f"Unsupported format '{format}'.")
    parameters = {}
    if report_type == "comparison":
        ids = [str(i) for i in (execution_ids or [])]
        if len(ids) < 2:
            raise ValueError("Comparison reports need at least 2 executions.")
        from modules.test_execution.models import TestExecution

        executions = [TestExecution.objects.get(pk=i) for i in ids]  # preserves caller order
        data = build_comparison_data(executions)
        parameters = {"execution_ids": ids}
        default_title = "Comparison: " + " vs ".join(e.config_snapshot.get("configuration_name", str(e.pk)[:8])
                                                    for e in executions)
        primary = executions[0]
    else:
        if execution is None:
            raise ValueError("An execution is required for this report type.")
        data = build_execution_report_data(execution, report_type)
        parameters = {"execution_id": str(execution.pk)}
        default_title = f"{report_type} — {execution.pk}"
        primary = execution

    report = TestReport.objects.create(
        execution=primary, report_type=report_type, format=format,
        title=title or default_title, parameters=parameters,
        status="failed", generated_by=actor)
    try:
        payload = RENDERERS[format](data, report.title)
        report.file_path = _write_file(report, payload)
        report.status = "generated"
        report.error_message = ""
    except Exception as exc:
        report.status = "failed"
        report.error_message = f"{type(exc).__name__}: {exc}"
    report.save(update_fields=["file_path", "status", "error_message", "updated_at"])
    record_audit(actor, "report.generated", "reports.TestReport", report.pk,
                 f"Report {report.report_type} ({format}) -> {report.status} {report.file_path}",
                 metadata={"parameters": parameters}, request=request)
    return report
