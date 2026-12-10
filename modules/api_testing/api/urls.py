from django.urls import path

from .views import (
    TestCaseBulkRunAPIView,
    TestCaseDetailAPIView,
    TestCaseListCreateAPIView,
    TestCaseRunAPIView,
)

urlpatterns = [
    path("run-bulk/", TestCaseBulkRunAPIView.as_view(), name="api-test-bulk-run"),
    path("", TestCaseListCreateAPIView.as_view(), name="api-test-case-list"),
    path("<uuid:pk>/", TestCaseDetailAPIView.as_view(), name="api-test-case-detail"),
    path("<uuid:pk>/run/", TestCaseRunAPIView.as_view(), name="api-test-case-run"),
]
