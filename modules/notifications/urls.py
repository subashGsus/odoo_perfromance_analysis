from django.urls import path

from modules.notifications.views.pages import NotificationListView

urlpatterns = [
    path("", NotificationListView.as_view(), name="notification-list"),
]
