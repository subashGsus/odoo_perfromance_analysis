from django.urls import path

from modules.api_registry.views.pages import (
    DiscoveryView,
    EndpointFormView,
    EndpointListView,
    OpenAPIDiscoveryView,
)

urlpatterns = [
    path("", EndpointListView.as_view(), name="api-registry-list"),
    path("new/", EndpointFormView.as_view(), name="api-registry-create"),
    path("discovery/", DiscoveryView.as_view(), name="api-registry-discovery"),
    path("discovery/openapi/", OpenAPIDiscoveryView.as_view(), name="api-registry-discovery-openapi-page"),
    path("<uuid:pk>/edit/", EndpointFormView.as_view(), name="api-registry-edit"),
]
