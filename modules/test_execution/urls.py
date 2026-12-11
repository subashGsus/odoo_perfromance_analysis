from django.urls import path

from modules.test_execution.views.pages import (
    ConsoleRunDetailView,
    EmployeeConsoleActionView,
    ExecutionCreateView,
    ExecutionDetailView,
    ExecutionListView,
    ExecutionLiveView,
    ExecutionResultsView,
)

urlpatterns = [
    path("", ExecutionListView.as_view(), name="execution-list"),
    path("new/", ExecutionCreateView.as_view(), name="execution-create"),
    path("console/action/", EmployeeConsoleActionView.as_view(), name="console-action"),
    path("console/runs/<uuid:pk>/", ConsoleRunDetailView.as_view(), name="console-run-detail"),
    path("<uuid:pk>/", ExecutionDetailView.as_view(), name="execution-detail"),
    path("<uuid:pk>/live/", ExecutionLiveView.as_view(), name="execution-live"),
    path("<uuid:pk>/results/", ExecutionResultsView.as_view(), name="execution-results"),
]
