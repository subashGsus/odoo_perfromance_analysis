"""Notification creation service (used by execution/report flows)."""
from modules.notifications.models import Notification


def notify_user(user, title, message="", level="info", link=""):
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    return Notification.objects.create(
        user=user, title=title, message=message, level=level, link=link)
