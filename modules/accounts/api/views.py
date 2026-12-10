"""Accounts APIViews: current user + user activate/deactivate (no ViewSets)."""
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.accounts.serializers import ApplicationUserSerializer
from modules.accounts.services.users import UserAdminError, toggle_user_active
from modules.core.permissions import PlatformPermission
from modules.core.responses import error_response, success_response

User = get_user_model()


class MeAPIView(APIView):
    """GET /api/accounts/me/ — identity, role and effective permission codenames."""
    permission_classes = [PlatformPermission]
    required_permission = None  # any authenticated platform user

    def get(self, request):
        user = request.user
        data = ApplicationUserSerializer(user).data
        data["permission_codenames"] = sorted(user.permission_codenames) if not user.is_superuser else ["*"]
        return success_response("Current user.", data)


class UserToggleActiveAPIView(APIView):
    """POST /api/accounts/users/<uuid>/toggle-active/ (ace: accounts.manage_users)."""
    permission_classes = [PlatformPermission]
    required_permission = "accounts.manage_users"

    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        try:
            updated = toggle_user_active(request.user, target, request=request)
        except UserAdminError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return error_response("Cannot change active state.", errors=detail, status=400)
        return success_response(
            f"User '{updated.username}' {'activated' if updated.is_active else 'deactivated'}.",
            {"id": str(updated.id), "username": updated.username, "is_active": updated.is_active},
        )
