from django.urls import path

from modules.hrms.views.pages import HrmsConfigView

urlpatterns = [
    path("config/", HrmsConfigView.as_view(), name="hrms-config"),
]
