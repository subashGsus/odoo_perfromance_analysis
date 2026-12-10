from django.urls import path

from .views import MeAPIView, UserToggleActiveAPIView

urlpatterns = [
    path("me/", MeAPIView.as_view(), name="api-accounts-me"),
    path("users/<uuid:pk>/toggle-active/", UserToggleActiveAPIView.as_view(), name="api-accounts-user-toggle-active"),
]
