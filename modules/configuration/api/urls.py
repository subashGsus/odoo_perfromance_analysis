from django.urls import path

from .views import PlatformSettingsAPIView

urlpatterns = [
    path("", PlatformSettingsAPIView.as_view(), name="api-platform-settings"),
]
