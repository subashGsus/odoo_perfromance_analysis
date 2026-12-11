from django.urls import path

from modules.api_testing.views.pages import TestCaseFormView, TestCaseListView

urlpatterns = [
    path("", TestCaseListView.as_view(), name="api-test-case-list"),
    path("new/", TestCaseFormView.as_view(), name="api-test-case-create"),
    path("<uuid:pk>/edit/", TestCaseFormView.as_view(), name="api-test-case-edit"),
]
