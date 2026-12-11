"""Platform permission check for APIViews.

Usage on a view:
    class SomeAPIView(APIView):
        permission_classes = [PlatformPermission]
        required_permission = "executions.run"

`required_permission = None` means "any authenticated platform user"
(used by /api/accounts/me/). Super Admins pass every check
(see ApplicationUser.has_platform_permission).
"""
from rest_framework.permissions import BasePermission


class PlatformPermission(BasePermission):
    required_permission = None
    message = "You do not have permission to perform this action."

    def has_permission(self, request, view):
        user = request.user
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        codename = getattr(view, "required_permission", self.required_permission)
        if codename is None:
            return True
        checker = getattr(user, "has_platform_permission", None)
        return bool(checker and checker(codename))


def platform_permission(codename):
    """Factory for one-off checks: permission_classes=[platform_permission('x.y')]."""

    class _PlatformPermission(PlatformPermission):
        required_permission = codename

    return _PlatformPermission
