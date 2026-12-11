from django.urls import path

from .views import AnalyzeExecutionAPIView, ExecutionIssuesAPIView, IssueListAPIView, LiveExecutionAPIView

urlpatterns = [
    path("executions/<uuid:pk>/live/", LiveExecutionAPIView.as_view(), name="api-monitoring-live"),
    path("executions/<uuid:pk>/issues/", ExecutionIssuesAPIView.as_view(), name="api-monitoring-execution-issues"),
    path("executions/<uuid:pk>/analyze/", AnalyzeExecutionAPIView.as_view(), name="api-monitoring-analyze"),
    path("issues/", IssueListAPIView.as_view(), name="api-monitoring-issues"),
]
