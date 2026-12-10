"""Configuration read API (env-managed settings; secrets never exposed)."""
from rest_framework.views import APIView

from modules.configuration.services.settings_view import get_settings_snapshot
from modules.core.permissions import PlatformPermission
from modules.core.responses import success_response


class PlatformSettingsAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "settings.manage"

    def get(self, request):
        return success_response("Effective platform configuration.", get_settings_snapshot())
