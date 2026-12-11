from django.urls import path

from .views import NotificationListAPIView, NotificationMarkAllReadAPIView, NotificationMarkReadAPIView

urlpatterns = [
    path("", NotificationListAPIView.as_view(), name="api-notification-list"),
    path("read-all/", NotificationMarkAllReadAPIView.as_view(), name="api-notification-read-all"),
    path("<uuid:pk>/read/", NotificationMarkReadAPIView.as_view(), name="api-notification-read"),
]
