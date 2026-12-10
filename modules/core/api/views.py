"""Core APIViews (Stage 2: health check used by deployment/smoke tests)."""
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from modules.core.responses import success_response


class HealthAPIView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return success_response("OK", {"status": "ok", "service": "odoo-performance-platform"})
