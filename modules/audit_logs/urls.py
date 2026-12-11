from django.urls import path

from modules.audit_logs.views.pages import AuditLogListView

urlpatterns = [
    path("", AuditLogListView.as_view(), name="audit-log-list"),
]
