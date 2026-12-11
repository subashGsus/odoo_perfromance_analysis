"""Monitoring APIs: live series (existing) + bottleneck issues."""
from collections import defaultdict

from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import success_response
from modules.load_testing.models import PerformanceMetric, SystemMetric
from modules.monitoring.models import PerformanceIssue
from modules.monitoring.serializers import PerformanceIssueSerializer
from modules.monitoring.services.issues import analyze_execution
from modules.test_execution.models import TestExecution


def _bucket_payload(row):
    return {
        "bucket_start": row.bucket_start.isoformat(),
        "requests": row.requests, "errors": row.errors, "timeouts": row.timeouts,
        "avg_ms": row.avg_ms, "error_rate": row.error_rate,
        "login_success": row.login_success, "login_failures": row.login_failures,
        "rps": round(row.requests / 5.0, 2),  # 5-second buckets
    }


class LiveExecutionAPIView(APIView):
    """GET /api/monitoring/executions/<id>/live/ — poll every ~3s from the live page.

    Series are the persisted 5s buckets (overall + per-module). Anything not
    measured (e.g. Odoo server CPU) is simply absent — never estimated.
    """
    permission_classes = [PlatformPermission]
    required_permission = "monitoring.view"

    def get(self, request, pk):
        execution = get_object_or_404(TestExecution, pk=pk)
        overall = PerformanceMetric.objects.filter(
            execution=execution, endpoint__isnull=True, path_label="").order_by("bucket_start")
        by_module = defaultdict(list)
        module_rows = (PerformanceMetric.objects.filter(execution=execution)
                       .exclude(module="")
                       .order_by("bucket_start"))
        for row in module_rows:
            by_module[row.module].append(_bucket_payload(row))
        latest_system = SystemMetric.objects.filter(execution=execution).order_by("-bucket_start").first()
        system_series = list(SystemMetric.objects.filter(execution=execution).order_by("-bucket_start")[:60])[::-1]
        snapshot = execution.config_snapshot or {}
        return success_response("Live execution data.", {
            "execution_id": str(execution.pk),
            "status": execution.status,
            "planned_users": execution.planned_users,
            "spawned_users": execution.spawned_users,
            "authenticated_users": execution.authenticated_users,
            "login_success": execution.login_success,
            "login_failures": execution.login_failures,
            "total_requests": execution.total_requests,
            "total_errors": execution.total_errors,
            "environment": snapshot.get("environment_name"),
            "scenario": snapshot.get("scenario_name"),
            "started_at": execution.started_at.isoformat() if execution.started_at else None,
            "series": [_bucket_payload(r) for r in overall],
            "series_by_module": dict(by_module),
            "runner": {
                "cpu_percent": latest_system.cpu_percent if latest_system else None,
                "memory_mb": latest_system.memory_mb if latest_system else None,
                "series": [{"bucket_start": m.bucket_start.isoformat(),
                            "cpu_percent": m.cpu_percent, "memory_mb": m.memory_mb}
                           for m in system_series],
            },
            "logs": [{"level": log.level, "message": log.message,
                      "created_at": log.created_at.isoformat()}
                     for log in execution.logs.order_by("-id")[:25]],
        })


class ExecutionIssuesAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "monitoring.view"

    def get(self, request, pk):
        execution = get_object_or_404(TestExecution, pk=pk)
        qs = execution.issues.order_by("-created_at")
        return EnvelopePagination().paginate_list(qs, PerformanceIssueSerializer, request, view=self)


class IssueListAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "monitoring.view"

    def get(self, request):
        qs = PerformanceIssue.objects.select_related("execution").order_by("-created_at")
        if request.query_params.get("severity"):
            qs = qs.filter(severity=request.query_params["severity"])
        return EnvelopePagination().paginate_list(qs, PerformanceIssueSerializer, request, view=self)


class AnalyzeExecutionAPIView(APIView):
    """POST re-run bottleneck rules over measured results (idempotent upsert)."""
    permission_classes = [PlatformPermission]
    required_permission = "executions.run"

    def post(self, request, pk):
        execution = get_object_or_404(TestExecution, pk=pk)
        created = analyze_execution(execution)
        issues = execution.issues.order_by("-created_at")
        return success_response(
            f"Analysis complete: {len(created)} issue(s) created/updated.",
            {"created_or_updated": len(created), "total_issues": issues.count(),
             "issues": PerformanceIssueSerializer(issues, many=True).data[:50]})
