from django.urls import path

from modules.monitoring.views.pages import ExecutionIssuesView, MonitoringHomeView

urlpatterns = [
    path("", MonitoringHomeView.as_view(), name="monitoring-home"),
    path("executions/<uuid:pk>/issues/", ExecutionIssuesView.as_view(), name="monitoring-execution-issues"),
]
