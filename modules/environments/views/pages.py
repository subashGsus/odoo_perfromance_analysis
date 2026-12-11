"""Environment + connection pages (TemplateViews)."""
from django.contrib import messages
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import FormView, ListView, TemplateView

from modules.accounts.views.pages import PermissionPageMixin
from modules.audit_logs.services.audit import record_audit
from modules.core.utils import apply_ordering
from modules.environments.forms import EnvironmentForm
from modules.environments.models import OdooEnvironment
from modules.environments.selectors import list_environments
from modules.odoo_connections.forms import ConnectionForm
from modules.odoo_connections.models import OdooConnection
from modules.odoo_connections.services.connections import create_connection, update_connection


class EnvironmentListView(PermissionPageMixin, ListView):
    template_name = "environments/list.html"
    context_object_name = "environments"
    paginate_by = 20
    required_permission = "environments.view"

    def get_queryset(self):
        qs = list_environments(search=self.request.GET.get("q", ""),
                               env_type=self.request.GET.get("env_type", ""))
        return apply_ordering(qs, ["name", "env_type", "created_at"],
                              self.request.GET.get("ordering", ""), "name")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.request.GET.get("q", "")
        context["env_type"] = self.request.GET.get("env_type", "")
        context["env_types"] = OdooEnvironment.env_type.field.choices
        context["breadcrumbs"] = [("Home", "/"), ("Environments", None)]
        return context


class EnvironmentFormView(PermissionPageMixin, FormView):
    template_name = "environments/form.html"
    form_class = EnvironmentForm
    required_permission = "environments.manage"

    def get_object(self):
        pk = self.kwargs.get("pk")
        return get_object_or_404(OdooEnvironment, pk=pk) if pk else None

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        obj = self.get_object()
        if obj is not None:
            kwargs["instance"] = obj
        return kwargs

    def form_valid(self, form):
        env = form.save(commit=False)
        is_new = env.pk is None
        env.save()
        self.object = env
        record_audit(self.request.user, "environment.created" if is_new else "environment.updated",
                     "environments.OdooEnvironment", env.pk,
                     f"{'Created' if is_new else 'Updated'} environment '{env.name}'", request=self.request)
        messages.success(self.request, f"Environment '{env.name}' saved.")
        return super().form_valid(form)

    def get_success_url(self):
        if getattr(self, "object", None) is not None:
            return reverse("environment-detail", args=[self.object.pk])
        return reverse("environment-list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        obj = self.get_object()
        context["environment"] = obj
        context["breadcrumbs"] = [("Home", "/"), ("Environments", "/environments/"),
                                  (obj.name if obj else "New Environment", None)]
        return context


class EnvironmentDetailView(PermissionPageMixin, TemplateView):
    template_name = "environments/detail.html"
    required_permission = "environments.view"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        env = get_object_or_404(OdooEnvironment, pk=self.kwargs["pk"])
        context["environment"] = env
        context["connections"] = env.connections.select_related("auth_config").all()
        context["auth_configurations"] = env.auth_configurations.all()
        context["breadcrumbs"] = [("Home", "/"), ("Environments", "/environments/"), (env.name, None)]
        return context


class ConnectionFormView(PermissionPageMixin, FormView):
    template_name = "environments/connection_form.html"
    form_class = ConnectionForm
    required_permission = "connections.manage"

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.environment = get_object_or_404(OdooEnvironment, pk=self.kwargs["pk"])
        self.connection = None
        if self.kwargs.get("conn_pk"):
            self.connection = get_object_or_404(
                OdooConnection, pk=self.kwargs["conn_pk"], environment=self.environment)

    def get_initial(self):
        initial = super().get_initial()
        if self.connection is not None:
            initial.update({
                "name": self.connection.name, "auth_type": self.connection.auth_type,
                "base_url": self.connection.base_url, "probe_username": self.connection.probe_username,
                "timeout_seconds": self.connection.timeout_seconds,
                "verify_tls": self.connection.verify_tls, "is_default": self.connection.is_default,
                "is_active": self.connection.is_active, "notes": self.connection.notes,
            })
        return initial

    def form_valid(self, form):
        data = form.cleaned_data
        credential = data.pop("credential", "")
        if self.connection is None:
            create_connection(
                self.request.user, self.environment, credential=credential,
                request=self.request, **data)
            messages.success(self.request, "Connection created.")
        else:
            update_connection(self.request.user, self.connection, data=data,
                              credential=credential or None, request=self.request)
            messages.success(self.request, "Connection updated.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("environment-detail", args=[self.environment.pk])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["environment"] = self.environment
        context["connection"] = self.connection
        context["breadcrumbs"] = [("Home", "/"), ("Environments", "/environments/"),
                                  (self.environment.name, f"/environments/{self.environment.pk}/"),
                                  ("Connection", None)]
        return context
