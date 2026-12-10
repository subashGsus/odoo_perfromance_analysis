"""Platform settings page (read-only view of env-managed configuration)."""
from django.views.generic import TemplateView

from modules.accounts.views.pages import PermissionPageMixin
from modules.configuration.services.settings_view import get_settings_snapshot


class PlatformSettingsView(PermissionPageMixin, TemplateView):
    template_name = "configuration/settings.html"
    required_permission = "settings.manage"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["snapshot"] = get_settings_snapshot()
        context["breadcrumbs"] = [("Home", "/"), ("Platform Settings", None)]
        return context
