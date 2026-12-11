from django.urls import path

from modules.dashboard.views.pages import DashboardView

urlpatterns = [
    path("", DashboardView.as_view(), name="dashboard"),
]
