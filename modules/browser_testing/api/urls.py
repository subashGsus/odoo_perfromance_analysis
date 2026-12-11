from django.urls import path

from .views import BrowserResultListAPIView, BrowserRunAPIView

urlpatterns = [
    path("", BrowserResultListAPIView.as_view(), name="api-browser-result-list"),
    path("run/", BrowserRunAPIView.as_view(), name="api-browser-run"),
]
