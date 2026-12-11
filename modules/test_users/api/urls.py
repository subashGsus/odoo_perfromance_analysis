from django.urls import path

from .views import TestUserDetailAPIView, TestUserImportAPIView, TestUserListCreateAPIView

urlpatterns = [
    path("import/", TestUserImportAPIView.as_view(), name="api-test-user-import"),
    path("", TestUserListCreateAPIView.as_view(), name="api-test-user-list"),
    path("<uuid:pk>/", TestUserDetailAPIView.as_view(), name="api-test-user-detail"),
]
