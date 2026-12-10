"""TestUser APIs (APIView classes only)."""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.audit_logs.services.audit import record_audit
from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import error_response, success_response
from modules.test_users.models import TestUser
from modules.test_users.selectors import list_test_users
from modules.test_users.serializers import TestUserSerializer, TestUserWriteSerializer
from modules.test_users.services.importer import ImportFormatError, import_test_users
from modules.test_users.services.users import create_test_user, update_test_user


def _is_active_param(request):
    if "is_active" not in request.query_params:
        return None
    return request.query_params.get("is_active", "").lower() in ("1", "true", "yes")


class TestUserListCreateAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "test_users.view" if self.request.method == "GET" else "test_users.manage"
        return super().get_permissions()

    def get(self, request):
        qs = list_test_users(
            environment_id=request.query_params.get("environment", ""),
            search=request.query_params.get("q", ""),
            role=request.query_params.get("role", ""),
            is_active=_is_active_param(request),
            ordering=request.query_params.get("ordering", "employee_code"),
        )
        return EnvelopePagination().paginate_list(qs, TestUserSerializer, request, view=self)

    def post(self, request):
        serializer = TestUserWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            user = create_test_user(request.user, data.pop("environment"),
                                    password=data.pop("password", ""), request=request, **data)
        except DjangoValidationError as exc:
            return error_response("Validation failed.", errors=exc.message_dict, status=400)
        return success_response("Test user created.", TestUserSerializer(user).data, status=201)


class TestUserDetailAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "test_users.view" if self.request.method == "GET" else "test_users.manage"
        return super().get_permissions()

    def get(self, request, pk):
        user = get_object_or_404(TestUser, pk=pk)
        return success_response("Test user fetched.", TestUserSerializer(user).data)

    def patch(self, request, pk):
        user = get_object_or_404(TestUser, pk=pk)
        serializer = TestUserWriteSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        password = data.pop("password", None)
        data.pop("environment", None)  # environment is immutable after creation (moves users via re-import)
        updated = update_test_user(request.user, user, data=data,
                                   password=password or None, request=request)
        return success_response("Test user updated.", TestUserSerializer(updated).data)

    def delete(self, request, pk):
        user = get_object_or_404(TestUser, pk=pk)
        user.soft_delete()
        record_audit(request.user, "test_user.deleted", "test_users.TestUser", user.pk,
                     f"Deleted test user {user.employee_code}", request=request)
        return success_response("Test user deleted.")


class TestUserImportAPIView(APIView):
    """POST /api/test-users/import/ (multipart: file + environment id) — row errors in data."""
    permission_classes = [PlatformPermission]
    required_permission = "test_users.import"

    def post(self, request):
        uploaded = request.FILES.get("file")
        environment_id = request.data.get("environment")
        if uploaded is None or not environment_id:
            return error_response("Both 'file' and 'environment' are required.", status=400)
        from modules.environments.models import OdooEnvironment

        environment = get_object_or_404(OdooEnvironment, pk=environment_id)
        dry_run = str(request.data.get("dry_run", "")).lower() in ("1", "true", "yes")
        try:
            result = import_test_users(
                request.user, environment, uploaded.read(), uploaded.name,
                dry_run=dry_run, request=request, source_label=uploaded.name)
        except ImportFormatError as exc:
            return error_response("Import file is invalid.", errors={"detail": exc.messages}, status=400)
        return success_response("Import processed.", result)
