from django.urls import path

from modules.browser_testing.views.pages import BrowserRunView, BrowserTestListView

urlpatterns = [
    path("", BrowserTestListView.as_view(), name="browser-test-list"),
    path("run/", BrowserRunView.as_view(), name="browser-test-run"),
]
