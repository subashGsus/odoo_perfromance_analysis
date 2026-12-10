"""Audit log page (read-only trail)."""
from django.views.generic import ListView

from modules.accounts.views.pages import PermissionPageMixin
from modules.audit_logs.models import AuditLog
from modules.core.utils import apply_search


class AuditLogListView(PermissionPageMixin, ListView):
    template_name = "audit_logs/list.html"
    context_object_name = "logs"
    paginate_by = 25
    required_permission = "audit.view"

    def get_queryset(self):
        qs = AuditLog.objects.select_related("actor").all()
        if self.request.GET.get("action"):
            qs = qs.filter(action=self.request.GET["action"])
        qs = apply_search(qs, ["action", "message", "entity_type"], self.request.GET.get("q", ""))
        return qs.order_by("-created_at")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.request.GET.get("q", "")
        context["selected_action"] = self.request.GET.get("action", "")
        context["actions"] = list(AuditLog.objects.values_list("action", flat=True).distinct().order_by("action"))
        context["breadcrumbs"] = [("Home", "/"), ("Audit Logs", None)]
        return context
