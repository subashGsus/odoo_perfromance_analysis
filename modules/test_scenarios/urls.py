from django.urls import path

from modules.test_scenarios.views.pages import ScenarioBuilderView, ScenarioCreateView, ScenarioListView

urlpatterns = [
    path("", ScenarioListView.as_view(), name="scenario-list"),
    path("new/", ScenarioCreateView.as_view(), name="scenario-create"),
    path("<uuid:pk>/builder/", ScenarioBuilderView.as_view(), name="scenario-builder"),
]
