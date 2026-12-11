"""Audit log read API (append-only; created via services/audit.record_audit)."""
from rest_framework.views import APIView

from modules.audit_logs.models import AuditLog
from modules.audit_logs.serializers import AuditLogSerializer
from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.utils import apply_search


class AuditLogListAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "audit.view"

    def get(self, request):
        qs = AuditLog.objects.select_related("actor").all()
        if request.query_params.get("action"):
            qs = qs.filter(action=request.query_params["action"])
        if request.query_params.get("entity_type"):
            qs = qs.filter(entity_type=request.query_params["entity_type"])
        qs = apply_search(qs, ["action", "message", "entity_type"], request.query_params.get("q", ""))
        qs = qs.order_by("-created_at")
        return EnvelopePagination().paginate_list(qs, AuditLogSerializer, request, view=self)
