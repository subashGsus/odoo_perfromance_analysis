from django.urls import path

from .views import (
    AuthConfigurationDetailAPIView,
    AuthConfigurationListCreateAPIView,
    ConnectionDetailAPIView,
    ConnectionListCreateAPIView,
    ConnectionTestAPIView,
)

urlpatterns = [
    path("configurations/", AuthConfigurationListCreateAPIView.as_view(), name="api-auth-config-list"),
    path("configurations/<uuid:pk>/", AuthConfigurationDetailAPIView.as_view(), name="api-auth-config-detail"),
    path("", ConnectionListCreateAPIView.as_view(), name="api-connection-list"),
    path("<uuid:pk>/", ConnectionDetailAPIView.as_view(), name="api-connection-detail"),
    path("<uuid:pk>/test-connection/", ConnectionTestAPIView.as_view(), name="api-connection-test"),
]
