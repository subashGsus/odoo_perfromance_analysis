"""Unread notification count for the topbar bell."""
from modules.notifications.models import Notification


def unread_count(request):
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return {"unread_notifications": 0}
    return {"unread_notifications": Notification.objects.filter(user=user, is_read=False).count()}
