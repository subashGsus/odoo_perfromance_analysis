from django.urls import path

from modules.user_groups.views.pages import GroupDetailView, GroupFormView, GroupListView

urlpatterns = [
    path("", GroupListView.as_view(), name="user-group-list"),
    path("new/", GroupFormView.as_view(), name="user-group-create"),
    path("<uuid:pk>/", GroupDetailView.as_view(), name="user-group-detail"),
    path("<uuid:pk>/edit/", GroupFormView.as_view(), name="user-group-edit"),
]
