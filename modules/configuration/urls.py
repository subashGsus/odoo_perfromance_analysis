from django.urls import path

from modules.configuration.views.pages import PlatformSettingsView

urlpatterns = [
    path("", PlatformSettingsView.as_view(), name="platform-settings"),
]
