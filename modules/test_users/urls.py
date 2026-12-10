from django.urls import path

from modules.test_users.views.pages import (
    TestUserExportView,
    TestUserFormView,
    TestUserImportView,
    TestUserListView,
)

urlpatterns = [
    path("", TestUserListView.as_view(), name="test-user-list"),
    path("new/", TestUserFormView.as_view(), name="test-user-create"),
    path("import/", TestUserImportView.as_view(), name="test-user-import"),
    path("export/", TestUserExportView.as_view(), name="test-user-export"),
    path("<uuid:pk>/edit/", TestUserFormView.as_view(), name="test-user-edit"),
]
