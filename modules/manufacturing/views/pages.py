"""Manufacturing module configuration page (read-only flows; live registry overview)."""
from django.db.models import Count, Q
from django.views.generic import TemplateView

from modules.accounts.views.pages import PermissionPageMixin
from modules.api_registry.models import APIEndpoint
from modules.test_scenarios.models import TestScenario


class ManufacturingConfigView(PermissionPageMixin, TemplateView):
    template_name = "manufacturing/config.html"
    required_permission = "api_registry.view"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        endpoints = (APIEndpoint.objects.filter(is_deleted=False)
                     .filter(Q(module="Manufacturing") | Q(path__contains="mrp")
                             | Q(path__contains="manufacturing") | Q(path__contains="/web/dataset"))
                     .order_by("path", "method"))
        context["endpoints"] = endpoints
        context["scenarios"] = (TestScenario.objects.filter(module="Manufacturing", is_deleted=False)
                                .annotate(step_count=Count("steps", distinct=True)).order_by("name"))
        context["breadcrumbs"] = [("Home", "/"), ("Manufacturing Configuration", None)]
        return context
