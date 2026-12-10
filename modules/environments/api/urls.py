from django.urls import path

from .views import EnvironmentDetailAPIView, EnvironmentListCreateAPIView

urlpatterns = [
    path("", EnvironmentListCreateAPIView.as_view(), name="api-environment-list"),
    path("<uuid:pk>/", EnvironmentDetailAPIView.as_view(), name="api-environment-detail"),
]
