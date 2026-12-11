"""Report APIs: generate (sync), list, detail, download."""
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import error_response, success_response
from modules.reports.models import FORMATS, REPORT_TYPES, TestReport
from modules.reports.selectors import list_reports
from modules.reports.serializers import TestReportSerializer
from modules.reports.services.generator import generate_report
from modules.test_execution.models import TestExecution


class ReportListAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "reports.view"

    def get(self, request):
        qs = list_reports(execution_id=request.query_params.get("execution", ""),
                          report_type=request.query_params.get("report_type", ""),
                          format=request.query_params.get("format", ""))
        return EnvelopePagination().paginate_list(qs, TestReportSerializer, request, view=self)


class ReportGenerateAPIView(APIView):
    """POST {report_type, format, execution?|execution_ids?, title?}"""
    permission_classes = [PlatformPermission]
    required_permission = "reports.generate"

    def post(self, request):
        report_type = request.data.get("report_type") or "execution_summary"
        fmt = (request.data.get("format") or "xlsx").lower()
        valid_types = {value for value, _ in REPORT_TYPES}
        valid_formats = {value for value, _ in FORMATS}
        if report_type not in valid_types:
            return error_response(f"report_type must be one of {sorted(valid_types)}.", status=400)
        if fmt not in valid_formats:
            return error_response(f"format must be one of {sorted(valid_formats)}.", status=400)
        execution = None
        execution_ids = request.data.get("execution_ids")
        if report_type == "comparison":
            if not isinstance(execution_ids, list) or len(execution_ids) < 2:
                return error_response("Comparison needs 'execution_ids' with at least 2 ids (baseline first).",
                                      status=400)
        else:
            exec_id = request.data.get("execution") or request.data.get("execution_id")
            if not exec_id:
                return error_response("An 'execution' id is required for this report type.", status=400)
            execution = get_object_or_404(TestExecution, pk=exec_id)
        try:
            report = generate_report(
                request.user, execution=execution, execution_ids=execution_ids,
                report_type=report_type, format=fmt,
                title=(request.data.get("title") or "").strip(), request=request)
        except (ValueError, TestExecution.DoesNotExist) as exc:
            return error_response(str(exc), status=400)
        status = 201 if report.status == "generated" else 500
        return success_response(f"Report {report.status}.", TestReportSerializer(report).data, status=status)


class ReportDetailAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "reports.view"

    def get(self, request, pk):
        report = get_object_or_404(TestReport, pk=pk)
        return success_response("Report fetched.", TestReportSerializer(report).data)


class ReportDownloadAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "reports.download"

    def get(self, request, pk):
        report = get_object_or_404(TestReport, pk=pk)
        if report.status != "generated" or not report.file_path:
            return error_response("Report file is not available.", status=404)
        path = Path(settings.MEDIA_ROOT) / report.file_path
        if not path.exists():
            raise Http404("Report file missing on server.")
        response = FileResponse(open(path, "rb"), as_attachment=True, filename=report.filename)
        return response
