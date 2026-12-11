"""Reports pages: list + generate (single & comparison) + download."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import FormView, ListView, TemplateView

from modules.accounts.views.pages import PermissionPageMixin
from modules.reports.forms import ComparisonReportForm, ReportGenerateForm
from modules.reports.models import TestReport
from modules.reports.selectors import list_reports
from modules.reports.services.generator import generate_report
from modules.test_execution.models import TestExecution


class ReportListView(PermissionPageMixin, ListView):
    template_name = "reports/list.html"
    context_object_name = "reports"
    paginate_by = 20
    required_permission = "reports.view"

    def get_queryset(self):
        return list_reports(report_type=self.request.GET.get("report_type", ""),
                            format=self.request.GET.get("format", ""))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["generate_form"] = ReportGenerateForm()
        context["comparison_form"] = ComparisonReportForm()
        context["can_generate"] = self.request.user.has_platform_permission("reports.generate")
        context["can_download"] = self.request.user.has_platform_permission("reports.download")
        context["breadcrumbs"] = [("Home", "/"), ("Reports", None)]
        return context


class ReportGenerateView(PermissionPageMixin, FormView):
    template_name = "reports/list.html"
    form_class = ReportGenerateForm
    required_permission = "reports.generate"

    def form_valid(self, form):
        data = form.cleaned_data
        report = generate_report(
            self.request.user, execution=data["execution"], report_type=data["report_type"],
            format=data["format"], title=data.get("title", ""), request=self.request)
        if report.status == "generated":
            messages.success(self.request, f"Report generated: {report.filename}")
        else:
            messages.error(self.request, f"Report generation failed: {report.error_message}")
        return redirect("reports-list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["reports"] = list_reports()[:20]
        context["comparison_form"] = ComparisonReportForm()
        context["can_download"] = True
        context["breadcrumbs"] = [("Home", "/"), ("Reports", None)]
        return context


class ReportCompareView(PermissionPageMixin, FormView):
    template_name = "reports/compare.html"
    form_class = ComparisonReportForm
    required_permission = "reports.generate"

    def form_valid(self, form):
        data = form.cleaned_data
        raw_ids = data["executions"]
        executions = list(TestExecution.objects.filter(pk__in=raw_ids).order_by("created_at"))
        ordered_ids = [str(e.pk) for e in executions]
        try:
            report = generate_report(
                self.request.user, execution_ids=ordered_ids, report_type="comparison",
                format=data["format"], title=data.get("title", ""), request=self.request)
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        if report.status == "generated":
            messages.success(self.request, f"Comparison report generated: {report.filename}")
        else:
            messages.error(self.request, f"Comparison failed: {report.error_message}")
        return redirect("reports-list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["breadcrumbs"] = [("Home", "/"), ("Reports", "/reports/"), ("Compare", None)]
        return context


class ReportDownloadView(PermissionPageMixin, TemplateView):
    """POST-free GET download handled by API view; this page view redirects for convenience."""
    required_permission = "reports.download"

    def get(self, request, *args, **kwargs):
        report = get_object_or_404(TestReport, pk=self.kwargs["pk"])
        return redirect(reverse("api-report-download", args=[report.pk]))
