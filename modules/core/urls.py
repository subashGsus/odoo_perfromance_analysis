from django.urls import path

from modules.core.views.pages import ApiDocsView

urlpatterns = [
    path("api/doc/", ApiDocsView.as_view(), name="api-docs"),
    path("api/docs/", ApiDocsView.as_view(), name="api-docs-alt"),
]
