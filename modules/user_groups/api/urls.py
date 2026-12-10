from django.urls import path

from .views import GroupDetailAPIView, GroupListCreateAPIView, GroupMembersAPIView

urlpatterns = [
    path("", GroupListCreateAPIView.as_view(), name="api-user-group-list"),
    path("<uuid:pk>/", GroupDetailAPIView.as_view(), name="api-user-group-detail"),
    path("<uuid:pk>/members/", GroupMembersAPIView.as_view(), name="api-user-group-members"),
]
