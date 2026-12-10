"""API test case pages: list (run/bulk actions via API), create/edit."""
from django.contrib import messages
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import FormView, ListView

from modules.accounts.views.pages import PermissionPageMixin
from modules.api_testing.forms import APITestCaseForm
from modules.api_testing.models import APITestCase
from modules.api_testing.selectors import list_test_cases
from modules.audit_logs.services.audit import record_audit
from modules.environments.models import OdooEnvironment


class TestCaseListView(PermissionPageMixin, ListView):
    template_name = "api_testing/list.html"
    context_object_name = "cases"
    paginate_by = 25
    required_permission = "api_registry.view"

    def get_queryset(self):
        return list_test_cases(environment_id=self.request.GET.get("environment", ""),
                               search=self.request.GET.get("q", ""))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.request.GET.get("q", "")
        context["environments"] = OdooEnvironment.objects.filter(is_deleted=False).order_by("name")
        context["selected_environment"] = self.request.GET.get("environment", "")
        context["can_run"] = self.request.user.has_platform_permission("api_testing.run")
        context["breadcrumbs"] = [("Home", "/"), ("API Test Cases", None)]
        return context


class TestCaseFormView(PermissionPageMixin, FormView):
    template_name = "api_testing/form.html"
    form_class = APITestCaseForm
    required_permission = "api_testing.run"

    def get_object(self):
        pk = self.kwargs.get("pk")
        return get_object_or_404(APITestCase, pk=pk) if pk else None

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        obj = self.get_object()
        if obj is not None:
            kwargs["instance"] = obj
        return kwargs

    def form_valid(self, form):
        case = form.save(commit=False)
        is_new = case.pk is None
        # A test case must bind an ACTIVE registry endpoint (safety rule).
        if not case.endpoint.is_active:
            form.add_error("endpoint", "Endpoint is inactive in the registry — activate it first.")
            return self.form_invalid(form)
        case.save()
        self.object = case
        record_audit(self.request.user,
                     "api_test_case.created" if is_new else "api_test_case.updated",
                     "api_testing.APITestCase", case.pk, f"{'Created' if is_new else 'Updated'} '{case.name}'",
                     request=self.request)
        messages.success(self.request, f"Test case '{case.name}' saved.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("api-test-case-list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["case"] = self.get_object()
        context["breadcrumbs"] = [("Home", "/"), ("API Test Cases", "/api-tests/"), ("Case", None)]
        return context
