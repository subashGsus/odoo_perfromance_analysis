from django.urls import path

from modules.environments.views.pages import (
    ConnectionFormView,
    EnvironmentDetailView,
    EnvironmentFormView,
    EnvironmentListView,
)

urlpatterns = [
    path("", EnvironmentListView.as_view(), name="environment-list"),
    path("new/", EnvironmentFormView.as_view(), name="environment-create"),
    path("<uuid:pk>/", EnvironmentDetailView.as_view(), name="environment-detail"),
    path("<uuid:pk>/edit/", EnvironmentFormView.as_view(), name="environment-edit"),
    path("<uuid:pk>/connections/new/", ConnectionFormView.as_view(), name="connection-create"),
    path("<uuid:pk>/connections/<uuid:conn_pk>/edit/", ConnectionFormView.as_view(), name="connection-edit"),
]
