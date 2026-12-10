from django.urls import path

from .views import ConfigurationDetailAPIView, ConfigurationListCreateAPIView

urlpatterns = [
    path("", ConfigurationListCreateAPIView.as_view(), name="api-test-configuration-list"),
    path("<uuid:pk>/", ConfigurationDetailAPIView.as_view(), name="api-test-configuration-detail"),
]
