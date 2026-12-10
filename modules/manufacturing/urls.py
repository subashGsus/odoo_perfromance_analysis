from django.urls import path

from modules.manufacturing.views.pages import ManufacturingConfigView

urlpatterns = [
    path("config/", ManufacturingConfigView.as_view(), name="manufacturing-config"),
]
