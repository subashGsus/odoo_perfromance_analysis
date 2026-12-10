"""API Registry pages: list, create/edit, discovery."""
from django.contrib import messages
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import FormView, ListView

from modules.accounts.views.pages import PermissionPageMixin
from modules.api_registry.forms import DiscoveryScanForm, EndpointForm, OpenAPIDiscoveryForm
from modules.api_registry.models import APIEndpoint, CATEGORIES, METHODS
from modules.api_registry.selectors import list_endpoints
from modules.api_registry.services.discovery import discover_from_source, import_openapi_json
from modules.api_registry.services.endpoints import create_endpoint, update_endpoint
from modules.audit_logs.services.audit import record_audit
from modules.core.utils import apply_ordering
from modules.environments.models import OdooEnvironment


class EndpointListView(PermissionPageMixin, ListView):
    template_name = "api_registry/list.html"
    context_object_name = "endpoints"
    paginate_by = 25
    required_permission = "api_registry.view"

    def get_queryset(self):
        qs = list_endpoints(
            environment_id=self.request.GET.get("environment", ""),
            module=self.request.GET.get("module", ""),
            method=self.request.GET.get("method", ""),
            is_active=(self.request.GET.get("is_active") == "true") if "is_active" in self.request.GET else None,
            search=self.request.GET.get("q", ""),
        )
        return apply_ordering(qs, ["name", "path", "module", "created_at"],
                              self.request.GET.get("ordering", ""), "name")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.request.GET.get("q", "")
        context["categories"] = CATEGORIES
        context["methods"] = METHODS
        context["environments"] = OdooEnvironment.objects.filter(is_deleted=False).order_by("name")
        context["selected_module"] = self.request.GET.get("module", "")
        context["selected_method"] = self.request.GET.get("method", "")
        context["selected_environment"] = self.request.GET.get("environment", "")
        context["can_manage"] = self.request.user.has_platform_permission("api_registry.manage")
        context["breadcrumbs"] = [("Home", "/"), ("API Registry", None)]
        return context


class EndpointFormView(PermissionPageMixin, FormView):
    template_name = "api_registry/form.html"
    form_class = EndpointForm
    required_permission = "api_registry.manage"

    def get_object(self):
        pk = self.kwargs.get("pk")
        return get_object_or_404(APIEndpoint, pk=pk) if pk else None

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        obj = self.get_object()
        if obj is not None:
            kwargs["instance"] = obj
        return kwargs

    def form_valid(self, form):
        data = form.cleaned_data
        obj = self.get_object()
        try:
            if obj is None:
                environment = data.pop("environment")
                self.object = create_endpoint(self.request.user, environment=environment,
                                              request=self.request, **data)
                messages.success(self.request, "Endpoint registered.")
            else:
                data.pop("environment", None)
                self.object = update_endpoint(self.request.user, obj, data=data, request=self.request)
                messages.success(self.request, "Endpoint updated.")
        except DjangoValidationError as exc:
            for field, msgs in exc.message_dict.items():
                for msg in msgs:
                    form.add_error(field if field in form.fields else None, msg)
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("api-registry-list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["endpoint"] = self.get_object()
        context["breadcrumbs"] = [("Home", "/"), ("API Registry", "/api-registry/"), ("Endpoint", None)]
        return context


class DiscoveryView(PermissionPageMixin, FormView):
    template_name = "api_registry/discovery.html"
    form_class = DiscoveryScanForm
    required_permission = "api_registry.manage"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("openapi_form", OpenAPIDiscoveryForm())
        context["breadcrumbs"] = [("Home", "/"), ("API Registry", "/api-registry/"), ("Discovery", None)]
        return context

    def form_valid(self, form):
        path = form.cleaned_data["path"]
        environment = form.cleaned_data.get("environment")
        result = discover_from_source(path, environment=environment)
        record_audit(self.request.user, "api_registry.discovery_scan", "api_registry.APIEndpoint", "",
                     f"Static discovery from {path}: {result}", request=self.request)
        context = self.get_context_data(form=form)
        context["scan_result"] = result
        context["openapi_form"] = OpenAPIDiscoveryForm()
        return self.render_to_response(context)


class OpenAPIDiscoveryView(PermissionPageMixin, FormView):
    template_name = "api_registry/discovery.html"
    form_class = OpenAPIDiscoveryForm
    required_permission = "api_registry.manage"

    def form_valid(self, form):
        uploaded = form.cleaned_data["file"]
        environment = form.cleaned_data.get("environment")
        try:
            result = import_openapi_json(uploaded.read(), environment=environment, filename=uploaded.name)
        except ValueError as exc:
            form.add_error("file", str(exc))
            return self.form_invalid(form)
        context = self.get_context_data(form=form)
        context["scan_result"] = result
        context["openapi_form"] = form
        return self.render_to_response(context)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["scan_form"] = DiscoveryScanForm()
        context.setdefault("openapi_form", self.form_class())
        context["breadcrumbs"] = [("Home", "/"), ("API Registry", "/api-registry/"), ("Discovery", None)]
        return context
