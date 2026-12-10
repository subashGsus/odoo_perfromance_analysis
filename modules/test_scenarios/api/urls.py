from django.urls import path

from .views import (
    ScenarioDetailAPIView,
    ScenarioDuplicateAPIView,
    ScenarioListCreateAPIView,
    ScenarioStepsAPIView,
)

urlpatterns = [
    path("", ScenarioListCreateAPIView.as_view(), name="api-scenario-list"),
    path("<uuid:pk>/", ScenarioDetailAPIView.as_view(), name="api-scenario-detail"),
    path("<uuid:pk>/steps/", ScenarioStepsAPIView.as_view(), name="api-scenario-steps"),
    path("<uuid:pk>/duplicate/", ScenarioDuplicateAPIView.as_view(), name="api-scenario-duplicate"),
]
