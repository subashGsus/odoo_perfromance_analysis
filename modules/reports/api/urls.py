from django.urls import path

from .views import ReportDetailAPIView, ReportDownloadAPIView, ReportGenerateAPIView, ReportListAPIView

urlpatterns = [
    path("generate/", ReportGenerateAPIView.as_view(), name="api-report-generate"),
    path("", ReportListAPIView.as_view(), name="api-report-list"),
    path("<uuid:pk>/", ReportDetailAPIView.as_view(), name="api-report-detail"),
    path("<uuid:pk>/download/", ReportDownloadAPIView.as_view(), name="api-report-download"),
]
