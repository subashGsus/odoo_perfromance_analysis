"""Notifications page (own notifications, mark-read actions)."""
from django.views.generic import ListView

from modules.accounts.views.pages import PermissionPageMixin
from modules.notifications.models import Notification


class NotificationListView(PermissionPageMixin, ListView):
    template_name = "notifications/list.html"
    context_object_name = "notifications"
    paginate_by = 25
    required_permission = None

    def get_queryset(self):
        qs = Notification.objects.filter(user=self.request.user)
        if self.request.GET.get("unread") == "true":
            qs = qs.filter(is_read=False)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["unread_count"] = Notification.objects.filter(user=self.request.user, is_read=False).count()
        context["show_unread_only"] = self.request.GET.get("unread") == "true"
        context["breadcrumbs"] = [("Home", "/"), ("Notifications", None)]
        return context
