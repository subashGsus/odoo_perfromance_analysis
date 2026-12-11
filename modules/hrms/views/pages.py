"""HRMS module configuration page (live registry + preset overview)."""
from django.db.models import Count
from django.views.generic import TemplateView

from modules.accounts.views.pages import PermissionPageMixin
from modules.api_registry.models import APIEndpoint
from modules.test_scenarios.models import TestScenario


class HrmsConfigView(PermissionPageMixin, TemplateView):
    template_name = "hrms/config.html"
    required_permission = "api_registry.view"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        endpoints = (APIEndpoint.objects.filter(path__startswith="/api/v1/hrms", is_deleted=False)
                     .order_by("path", "method"))
        context["endpoints"] = endpoints
        context["endpoint_count"] = endpoints.count()
        context["active_count"] = endpoints.filter(is_active=True).count()
        context["pending_count"] = endpoints.filter(requires_odoo_deployment=True).count()
        context["scenarios"] = (TestScenario.objects.filter(module="HRMS", is_deleted=False)
                                .annotate(step_count=Count("steps", distinct=True)).order_by("name"))
        context["breadcrumbs"] = [("Home", "/"), ("HRMS Configuration", None)]
        return context
