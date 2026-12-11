from django.urls import path

from .views import (
    ConsoleReferenceDataAPIView,
    ConsoleRefreshAPIView,
    ConsoleRunStatusAPIView,
    ExecutionDetailAPIView,
    ExecutionListCreateAPIView,
    ExecutionLogsAPIView,
    ExecutionPauseAPIView,
    ExecutionResumeAPIView,
    ExecutionStartAPIView,
    ExecutionStopAPIView,
)

urlpatterns = [
    path("console/reference-data/", ConsoleReferenceDataAPIView.as_view(), name="api-console-reference-data"),
    path("console/runs/<uuid:pk>/", ConsoleRunStatusAPIView.as_view(), name="api-console-run-status"),
    path("console/runs/<uuid:pk>/refresh-status/", ConsoleRefreshAPIView.as_view(), name="api-console-run-refresh"),
    path("", ExecutionListCreateAPIView.as_view(), name="api-execution-list"),
    path("<uuid:pk>/", ExecutionDetailAPIView.as_view(), name="api-execution-detail"),
    path("<uuid:pk>/start/", ExecutionStartAPIView.as_view(), name="api-execution-start"),
    path("<uuid:pk>/pause/", ExecutionPauseAPIView.as_view(), name="api-execution-pause"),
    path("<uuid:pk>/resume/", ExecutionResumeAPIView.as_view(), name="api-execution-resume"),
    path("<uuid:pk>/stop/", ExecutionStopAPIView.as_view(), name="api-execution-stop"),
    path("<uuid:pk>/logs/", ExecutionLogsAPIView.as_view(), name="api-execution-logs"),
]
