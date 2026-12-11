"""Monitoring pages: bottleneck overview + per-execution issues."""
from django.shortcuts import get_object_or_404
from django.views.generic import TemplateView

from modules.accounts.views.pages import PermissionPageMixin
from modules.monitoring.models import PerformanceIssue
from modules.test_execution.models import TestExecution


class MonitoringHomeView(PermissionPageMixin, TemplateView):
    template_name = "monitoring/home.html"
    required_permission = "monitoring.view"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["recent_issues"] = (PerformanceIssue.objects.select_related("execution")
                                    .order_by("-created_at")[:30])
        context["executions"] = (TestExecution.objects.order_by("-created_at")[:20])
        context["critical_count"] = PerformanceIssue.objects.filter(severity="critical").count()
        context["warning_count"] = PerformanceIssue.objects.filter(severity="warning").count()
        context["breadcrumbs"] = [("Home", "/"), ("Monitoring & Bottlenecks", None)]
        return context


class ExecutionIssuesView(PermissionPageMixin, TemplateView):
    template_name = "monitoring/issues.html"
    required_permission = "monitoring.view"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        execution = get_object_or_404(TestExecution, pk=self.kwargs["pk"])
        context["execution"] = execution
        context["issues"] = execution.issues.order_by("-created_at")
        context["can_analyze"] = self.request.user.has_platform_permission("executions.run")
        context["breadcrumbs"] = [("Home", "/"), ("Monitoring", "/monitoring/"),
                                  ("Execution Issues", None)]
        return context
