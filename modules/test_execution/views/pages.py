"""Execution pages: history, create-test, detail, live monitor, results."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import FormView, ListView, TemplateView

from modules.accounts.views.pages import PermissionPageMixin
from modules.core.utils import apply_ordering
from modules.environments.models import OdooEnvironment
from modules.load_testing.models import TestConfiguration
from modules.test_execution.forms import CreateTestForm
from modules.test_execution.models import ExecutionStatus, TestExecution
from modules.test_execution.selectors import list_executions
from modules.test_execution.services.console_runs import create_and_launch_run
from modules.test_execution.services.executions import create_execution, start_execution
from modules.test_users.models import TestUser
from modules.user_groups.models import TestUserGroup


class ExecutionListView(PermissionPageMixin, ListView):
    template_name = "test_execution/list.html"
    context_object_name = "executions"
    paginate_by = 20
    required_permission = "executions.view"

    def get_queryset(self):
        qs = list_executions(status=self.request.GET.get("status", ""),
                             environment_id=self.request.GET.get("environment", "") or None,
                             search=self.request.GET.get("q", ""))
        return apply_ordering(qs, ["created_at", "status"], "-created_at", "-created_at")

    def get_context_data(self, **kwargs):
        from modules.test_execution.models import EmployeeActionRun

        context = super().get_context_data(**kwargs)
        context["console_runs"] = (EmployeeActionRun.objects.select_related("environment")
                                   .order_by("-created_at")[:10])
        context["search_query"] = self.request.GET.get("q", "")
        context["statuses"] = ExecutionStatus.choices
        context["selected_status"] = self.request.GET.get("status", "")
        context["environments"] = OdooEnvironment.objects.filter(is_deleted=False).order_by("name")
        context["selected_environment"] = self.request.GET.get("environment", "")
        context["can_create"] = self.request.user.has_platform_permission("executions.create")
        context["breadcrumbs"] = [("Home", "/"), ("Executions", None)]
        return context


class ExecutionCreateView(PermissionPageMixin, FormView):
    template_name = "test_execution/create.html"
    form_class = CreateTestForm
    required_permission = "executions.create"

    def form_valid(self, form):
        data = form.cleaned_data
        group_ids = data.pop("user_groups") or []
        user_count = data.pop("user_count")
        groups = list(TestUserGroup.objects.filter(pk__in=group_ids, is_deleted=False))
        env = data["environment"]
        wrong_env = [g.name for g in groups if g.environment_id != env.pk]
        if wrong_env:
            form.add_error("user_groups", f"Groups belong to another environment: {', '.join(wrong_env)}")
            return self.form_invalid(form)
        data.pop("vu_preset", None)
        data.pop("user_count_custom", None)
        config = TestConfiguration.objects.create(
            created_by=self.request.user, user_count=user_count, **data)
        if groups:
            config.user_groups.set(groups)
        execution = create_execution(self.request.user, config, request=self.request)
        self.object = execution
        self._start_requested = self.request.POST.get("action") == "start"
        if self._start_requested:
            try:
                start_execution(self.request.user, execution, request=self.request)
                messages.success(self.request, f"Load test started for '{config.name}' — watch the Live Monitor.")
            except DjangoValidationError as exc:
                for msgs in exc.message_dict.values():
                    for msg in msgs:
                        messages.error(self.request, msg)
                self._start_requested = False
        else:
            messages.success(self.request, f"Draft execution created for '{config.name}' — review and press Start.")
        return super().form_valid(form)

    def get_success_url(self):
        if getattr(self, "_start_requested", False):
            return reverse("execution-live", args=[self.object.pk])
        return reverse("execution-detail", args=[self.object.pk])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Employee Test Console: environment's employees (all shown, checkbox-selectable)
        env_id = self.request.GET.get("console_env", "")
        environments = OdooEnvironment.objects.filter(is_active=True, is_deleted=False).order_by("name")
        selected_env = None
        if env_id:
            selected_env = environments.filter(pk=env_id).first()
        if selected_env is None:
            selected_env = environments.first()
        context["console_environments"] = environments
        context["console_environment"] = selected_env
        context["console_employees"] = (
            TestUser.objects.filter(environment=selected_env, is_deleted=False)
            .order_by("employee_code") if selected_env else TestUser.objects.none())
        context["breadcrumbs"] = [("Home", "/"), ("Executions", "/executions/"), ("Create Test", None)]
        return context


class EmployeeConsoleActionView(PermissionPageMixin, View):
    """POST from the console: selected employees × action → background run → run page."""
    required_permission = "executions.run"

    def post(self, request, *args, **kwargs):
        environment_id = request.POST.get("console_environment", "")
        action = (request.POST.get("console_action") or "login").strip()
        employee_ids = request.POST.getlist("employee_ids")
        if action not in ("login", "logout", "expense", "leave", "permission", "onduty",
                          "manufacturing_mo", "manufacturing_wo", "manufacturing_bom", "manufacturing_stock"):
            messages.error(request, "Unknown action.")
            return redirect("execution-create")
        if not environment_id or not employee_ids:
            messages.error(request, "Select an environment and at least one employee.")
            return redirect("execution-create")
        environment = get_object_or_404(OdooEnvironment, pk=environment_id)
        users = list(TestUser.objects.filter(pk__in=employee_ids, environment=environment,
                                             is_deleted=False).order_by("employee_code"))
        if not users:
            messages.error(request, "No valid employees selected for this environment.")
            return redirect("execution-create")
        parameters = {
            "reason": (request.POST.get("console_reason") or "").strip(),
            "amount": (request.POST.get("console_amount") or "100").strip(),
            "category_id": (request.POST.get("console_category_id") or "").strip() or None,
            "leave_type_id": (request.POST.get("console_leave_type_id") or "").strip() or None,
            "destination": (request.POST.get("console_destination") or "Client Site").strip(),
            "date": (request.POST.get("console_date") or "").strip() or None,
        }
        if action not in ("login", "logout") and not action.startswith("manufacturing_") \
                and not parameters["reason"]:
            messages.error(request, "Reason is required for expense / leave / permission / on-duty apply.")
            return redirect("execution-create")
        run = create_and_launch_run(request.user, environment, action, users, parameters, request=request)
        messages.success(request, f"{action} started for {len(users)} employee(s) — live log below.")
        return redirect("console-run-detail", pk=run.pk)


class ConsoleRunDetailView(PermissionPageMixin, TemplateView):
    template_name = "test_execution/console_run.html"
    required_permission = "executions.view"

    def get_context_data(self, **kwargs):
        from modules.test_execution.models import EmployeeActionRun

        context = super().get_context_data(**kwargs)
        context["run"] = get_object_or_404(
            EmployeeActionRun.objects.select_related("environment"), pk=self.kwargs["pk"])
        context["breadcrumbs"] = [("Home", "/"), ("Create Test", "/executions/new/"),
                                  ("Console Run", None)]
        return context


class ExecutionDetailView(PermissionPageMixin, TemplateView):
    template_name = "test_execution/detail.html"
    required_permission = "executions.view"

    def get_execution(self):
        return get_object_or_404(TestExecution, pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        execution = self.get_execution()
        context["execution"] = execution
        context["logs"] = execution.logs.order_by("-id")[:50]
        context["api_results"] = execution.api_results.all()[:20]
        context["can_run"] = self.request.user.has_platform_permission("executions.run")
        context["can_stop"] = self.request.user.has_platform_permission("executions.stop")
        context["is_production_env"] = (execution.config_snapshot or {}).get("environment_type") == "Production"
        context["breadcrumbs"] = [("Home", "/"), ("Executions", "/executions/"),
                                  (f"Execution {str(execution.pk)[:18]}…", None)]
        return context


class ExecutionLiveView(PermissionPageMixin, TemplateView):
    template_name = "test_execution/live.html"
    required_permission = "monitoring.view"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["execution"] = get_object_or_404(TestExecution, pk=self.kwargs["pk"])
        context["breadcrumbs"] = [("Home", "/"), ("Executions", "/executions/"),
                                  ("Live Monitor", None)]
        return context


class ExecutionResultsView(PermissionPageMixin, TemplateView):
    template_name = "test_execution/results.html"
    required_permission = "executions.view"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        execution = get_object_or_404(TestExecution, pk=self.kwargs["pk"])
        api_results = list(execution.api_results.all())
        modules = {}
        for row in api_results:
            agg = modules.setdefault(row.module or "(custom)", {
                "requests": 0, "errors": 0, "weighted_ms": 0.0, "with_latency": 0})
            agg["requests"] += row.requests
            agg["errors"] += row.errors
            if row.avg_ms is not None:
                agg["weighted_ms"] += row.avg_ms * row.requests
                agg["with_latency"] += row.requests
        for agg in modules.values():
            agg["avg_ms"] = round(agg["weighted_ms"] / agg["with_latency"], 2) if agg["with_latency"] else None
            agg["error_rate"] = round(agg["errors"] / agg["requests"] * 100, 2) if agg["requests"] else 0.0
        context["execution"] = execution
        context["api_results"] = api_results
        context["module_summary"] = modules
        context["user_results"] = execution.user_results.all()
        context["failed_logins"] = [u for u in context["user_results"] if not u.login_ok]
        context["breadcrumbs"] = [("Home", "/"), ("Executions", "/executions/"),
                                  ("Results", None)]
        return context
