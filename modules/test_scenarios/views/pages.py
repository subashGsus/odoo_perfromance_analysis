"""Scenario pages: list, meta form, visual step builder (classic POST save)."""
import json
import re

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import FormView, ListView, TemplateView

from modules.accounts.views.pages import PermissionPageMixin
from modules.api_registry.models import APIEndpoint
from modules.test_scenarios.forms import ScenarioForm
from modules.test_scenarios.models import TestScenario
from modules.test_scenarios.selectors import list_scenarios
from modules.test_scenarios.services.scenarios import create_scenario, replace_scenario_steps

STEP_KEY_RE = re.compile(r"^step_(endpoint|name|custom_path|method|payload|query|expected|wait|weight)_(\d+)$")


class ScenarioListView(PermissionPageMixin, ListView):
    template_name = "scenarios/list.html"
    context_object_name = "scenarios"
    paginate_by = 20
    required_permission = "scenarios.view"

    def get_queryset(self):
        return list_scenarios(module=self.request.GET.get("module", ""),
                              search=self.request.GET.get("q", ""))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.request.GET.get("q", "")
        context["can_manage"] = self.request.user.has_platform_permission("scenarios.manage")
        context["breadcrumbs"] = [("Home", "/"), ("Scenarios", None)]
        return context


class ScenarioCreateView(PermissionPageMixin, FormView):
    template_name = "scenarios/form.html"
    form_class = ScenarioForm
    required_permission = "scenarios.manage"

    def form_valid(self, form):
        data = form.cleaned_data
        self.object = create_scenario(self.request.user, request=self.request, **data)
        messages.success(self.request, f"Scenario '{self.object.name}' created — now add its steps.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("scenario-builder", args=[self.object.pk])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["breadcrumbs"] = [("Home", "/"), ("Scenarios", "/scenarios/"), ("New Scenario", None)]
        return context


class ScenarioBuilderView(PermissionPageMixin, TemplateView):
    template_name = "scenarios/builder.html"
    required_permission = "scenarios.view"

    def get_scenario(self):
        return get_object_or_404(TestScenario, pk=self.kwargs["pk"])

    def _endpoint_choices(self, scenario):
        qs = APIEndpoint.objects.filter(is_deleted=False)
        if scenario.environment_id:
            qs = qs.filter(Q(environment=scenario.environment) | Q(environment__isnull=True))
        return qs.order_by("path", "method")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        scenario = self.get_scenario()
        step_rows = []
        for step in scenario.steps.filter(is_deleted=False).order_by("order"):
            step_rows.append({
                "step": step,
                "payload_json": json.dumps(step.payload_template or {}, indent=1, default=str),
                "query_json": json.dumps(step.query_params or {}, indent=1, default=str),
            })
        context["scenario"] = scenario
        context["step_rows"] = step_rows
        context["endpoints"] = self._endpoint_choices(scenario)
        context["can_manage"] = self.request.user.has_platform_permission("scenarios.manage")
        context["breadcrumbs"] = [("Home", "/"), ("Scenarios", "/scenarios/"),
                                  (scenario.name, None), ("Builder", None)]
        return context

    def post(self, request, *args, **kwargs):
        if not request.user.has_platform_permission("scenarios.manage"):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied("You do not have permission to edit scenario steps.")
        scenario = self.get_scenario()
        indices = sorted({int(m.group(2)) for key in request.POST.keys()
                          for m in [STEP_KEY_RE.match(key)] if m})
        steps, errors = [], []
        valid_endpoints = {str(e.pk): e for e in self._endpoint_choices(scenario)}
        for i in indices:
            def val(field):
                return request.POST.get(f"step_{field}_{i}", "").strip()

            endpoint_id = val("endpoint")
            name, custom_path, method = val("name"), val("custom_path"), (val("method") or "GET").upper()
            if not endpoint_id and not custom_path and not name:
                continue
            try:
                payload = json.loads(val("payload") or "{}")
                query = json.loads(val("query") or "{}")
                expected = int(val("expected") or 200)
                wait = float(val("wait") or 0)
                weight = max(1, int(val("weight") or 1))
            except (ValueError, json.JSONDecodeError) as exc:
                errors.append(f"Step row {i + 1}: {exc}")
                continue
            if endpoint_id and endpoint_id not in valid_endpoints:
                errors.append(f"Step row {i + 1}: selected endpoint is not available for this scenario.")
                continue
            steps.append({
                "step_name": name, "endpoint": endpoint_id or None,
                "custom_path": custom_path, "method": method,
                "payload_template": payload, "query_params": query,
                "expected_status": expected, "wait_seconds_after": wait,
                "weight": weight, "enabled": (f"step_enabled_{i}" in request.POST),
            })
        if errors:
            for error in errors[:10]:
                messages.error(request, error)
            return redirect("scenario-builder", pk=scenario.pk)
        try:
            replace_scenario_steps(request.user, scenario, steps, request=request)
        except Exception as exc:  # service ValidationError with message_dict
            detail = getattr(exc, "message_dict", None) or getattr(exc, "messages", [str(exc)])
            messages.error(request, str(detail))
            return redirect("scenario-builder", pk=scenario.pk)
        messages.success(request, f"Steps saved ({len(steps)} step(s)) for '{scenario.name}'.")
        return redirect("scenario-builder", pk=scenario.pk)
