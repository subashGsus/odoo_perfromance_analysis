from django.urls import path

from .views import (
    DiscoveryOpenAPIAPIView,
    DiscoveryScanAPIView,
    EndpointDetailAPIView,
    EndpointListCreateAPIView,
    EndpointToggleActiveAPIView,
)

urlpatterns = [
    path("discovery/scan/", DiscoveryScanAPIView.as_view(), name="api-registry-discovery-scan"),
    path("discovery/openapi/", DiscoveryOpenAPIAPIView.as_view(), name="api-registry-discovery-openapi"),
    path("", EndpointListCreateAPIView.as_view(), name="api-endpoint-list"),
    path("<uuid:pk>/", EndpointDetailAPIView.as_view(), name="api-endpoint-detail"),
    path("<uuid:pk>/toggle-active/", EndpointToggleActiveAPIView.as_view(), name="api-endpoint-toggle-active"),
]
