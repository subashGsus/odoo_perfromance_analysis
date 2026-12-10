"""Dashboard summary API (real DB counts; unavailable metrics are null, never faked)."""
from collections import defaultdict
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.views import APIView

from modules.accounts.models import Role
from modules.core.permissions import PlatformPermission
from modules.core.responses import success_response

User = get_user_model()


class DashboardSummaryAPIView(APIView):
    """GET /api/dashboard/summary/?environment=&project=&module=&from=&to=

    Filters apply to execution aggregates + recent activity. Cards:
    environments, test users, API endpoints, scenarios, executions (total/
    running/success/failed), issues; performance: avg/P95/RPS/error%/login%.
    """
    permission_classes = [PlatformPermission]
    required_permission = "dashboard.view"

    def get(self, request):
        from modules.api_registry.models import APIEndpoint
        from modules.environments.models import OdooEnvironment
        from modules.load_testing.models import APIExecutionResult
        from modules.monitoring.models import PerformanceIssue
        from modules.test_execution.models import TestExecution
        from modules.test_scenarios.models import TestScenario
        from modules.test_users.models import TestUser

        env_qs = OdooEnvironment.objects.filter(is_deleted=False)
        env_filter = request.query_params.get("environment", "")
        project_filter = request.query_params.get("project", "")
        module_filter = request.query_params.get("module", "")
        from_dt = request.query_params.get("from", "")
        to_dt = request.query_params.get("to", "")

        if env_filter:
            env_qs = env_qs.filter(pk=env_filter)
        if project_filter:
            env_qs = env_qs.filter(project__icontains=project_filter)

        executions = TestExecution.objects.all()
        if env_filter:
            executions = executions.filter(config_snapshot__environment_id=env_filter)
        if project_filter:
            executions = executions.filter(config_snapshot__environment_name__in=
                                           list(env_qs.values_list("name", flat=True)))
        if module_filter:
            executions = executions.filter(config_snapshot__scenario_name__icontains=module_filter)
        if from_dt:
            executions = executions.filter(created_at__gte=from_dt)
        if to_dt:
            executions = executions.filter(created_at__lte=to_dt)

        env_ids = list(env_qs.values_list("pk", flat=True))
        by_status = dict(executions.values_list("status").annotate(c=Count("id")).values_list("status", "c"))
        total_executions = executions.count()

        since = timezone.now() - timedelta(days=14)
        trend_base = TestExecution.objects.filter(created_at__gte=since)
        if env_filter:
            trend_base = trend_base.filter(config_snapshot__environment_id=env_filter)
        trend_qs = (trend_base.annotate(day=TruncDate("created_at"))
                    .values("day").annotate(count=Count("id")).order_by("day"))
        trend_by_day = {row["day"].isoformat(): row["count"] for row in trend_qs}
        labels, counts = [], []
        for offset in range(15):
            day = (timezone.now().date() - timedelta(days=14 - offset)).isoformat()
            labels.append(day)
            counts.append(trend_by_day.get(day, 0))

        # Performance aggregates from finalized API results (weighted by requests)
        api_qs = APIExecutionResult.objects.filter(execution__in=executions)
        if module_filter:
            api_qs = api_qs.filter(module__iexact=module_filter)
        total_requests = sum(api_qs.values_list("requests", flat=True))
        total_errors = sum(api_qs.values_list("errors", flat=True))
        weighted = 0.0
        with_latency = 0
        worst_p95 = None
        for row in api_qs.values("requests", "avg_ms", "p95_ms"):
            if row["avg_ms"] is not None:
                weighted += row["avg_ms"] * row["requests"]
                with_latency += row["requests"]
            if row["p95_ms"] is not None:
                worst_p95 = row["p95_ms"] if worst_p95 is None else max(worst_p95, row["p95_ms"])
        total_planned = sum(executions.values_list("planned_users", flat=True))
        total_login_ok = sum(executions.values_list("login_success", flat=True))
        total_duration = 0.0
        for row in executions.exclude(started_at__isnull=True).exclude(finished_at__isnull=True) \
                .values("started_at", "finished_at"):
            total_duration += (row["finished_at"] - row["started_at"]).total_seconds()

        recent_executions = [{
            "id": str(e.pk), "configuration": (e.config_snapshot or {}).get("configuration_name", ""),
            "environment": (e.config_snapshot or {}).get("environment_name", ""),
            "status": e.status, "planned_users": e.planned_users,
            "total_requests": e.total_requests, "total_errors": e.total_errors,
            "created_at": e.created_at.isoformat(),
        } for e in executions.order_by("-created_at")[:10]]
        recent_issues = [{
            "severity": i.severity, "title": i.title, "rule": i.rule,
            "endpoint": i.endpoint_label, "created_at": i.created_at.isoformat(),
        } for i in PerformanceIssue.objects.filter(
            execution__in=executions).order_by("-created_at")[:10]]

        data = {
            "platform_users_total": User.objects.count(),
            "platform_users_active": User.objects.filter(is_active=True).count(),
            "roles_total": Role.objects.count(),
            "environments_total": env_qs.count(),
            "test_users_total": TestUser.objects.filter(environment_id__in=env_ids).count() if env_ids
                                else TestUser.objects.count(),
            "api_endpoints_total": APIEndpoint.objects.filter(is_deleted=False).count(),
            "api_endpoints_active": APIEndpoint.objects.filter(is_active=True, is_deleted=False).count(),
            "scenarios_total": TestScenario.objects.filter(is_deleted=False).count(),
            "executions_total": total_executions,
            "executions_running": by_status.get("running", 0) + by_status.get("paused", 0),
            "executions_successful": by_status.get("completed", 0) + by_status.get("completed_with_warnings", 0),
            "executions_failed": by_status.get("failed", 0),
            "open_issues_total": PerformanceIssue.objects.count(),
            "performance": {
                "avg_response_ms": round(weighted / with_latency, 1) if with_latency else None,
                "worst_p95_ms": worst_p95,
                "error_rate_pct": round(total_errors / total_requests * 100, 2) if total_requests else None,
                "login_success_pct": round(total_login_ok / total_planned * 100, 1) if total_planned else None,
                "avg_rps": round(total_requests / total_duration, 2) if total_duration else None,
            },
            "executions_note": ("No executions recorded yet for these filters." if total_executions == 0
                                else f"{total_executions} execution(s) match filters."),
            "trend_14d": {"labels": labels, "counts": counts},
            "recent_executions": recent_executions,
            "recent_issues": recent_issues,
            "environments": [{"id": str(e.pk), "name": e.name, "base_url": e.base_url,
                              "connection_status": e.connection_status} for e in env_qs.order_by("name")],
        }
        return success_response("Dashboard summary.", data)
