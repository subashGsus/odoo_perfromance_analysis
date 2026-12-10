from django.urls import path

from modules.reports.views.pages import (
    ReportCompareView,
    ReportDownloadView,
    ReportGenerateView,
    ReportListView,
)

urlpatterns = [
    path("", ReportListView.as_view(), name="reports-list"),
    path("generate/", ReportGenerateView.as_view(), name="reports-generate"),
    path("compare/", ReportCompareView.as_view(), name="reports-compare"),
    path("<uuid:pk>/download/", ReportDownloadView.as_view(), name="reports-download"),
]
