"""User-group APIs (APIView classes only)."""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.views import APIView

from modules.audit_logs.services.audit import record_audit
from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import error_response, success_response
from modules.user_groups.models import TestUserGroup
from modules.user_groups.selectors import list_groups
from modules.user_groups.serializers import TestUserGroupSerializer, TestUserGroupWriteSerializer
from modules.user_groups.services.groups import create_group, set_group_members, update_group


class GroupListCreateAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "test_users.view" if self.request.method == "GET" else "test_users.manage"
        return super().get_permissions()

    def get(self, request):
        qs = list_groups(environment_id=request.query_params.get("environment", ""),
                         search=request.query_params.get("q", ""))
        return EnvelopePagination().paginate_list(qs, TestUserGroupSerializer, request, view=self)

    def post(self, request):
        serializer = TestUserGroupWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            group = create_group(request.user, data.pop("environment"),
                                 user_ids=data.pop("user_ids", []), request=request, **data)
        except DjangoValidationError as exc:
            return error_response("Validation failed.", errors=exc.message_dict, status=400)
        return success_response("User group created.", TestUserGroupSerializer(group).data, status=201)


class GroupDetailAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "test_users.view" if self.request.method == "GET" else "test_users.manage"
        return super().get_permissions()

    def get(self, request, pk):
        group = get_object_or_404(TestUserGroup, pk=pk)
        return success_response("User group fetched.", TestUserGroupSerializer(group).data)

    def patch(self, request, pk):
        group = get_object_or_404(TestUserGroup, pk=pk)
        serializer = TestUserGroupWriteSerializer(group, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user_ids = data.pop("user_ids", None)
        data.pop("environment", None)
        try:
            updated = update_group(request.user, group, data=data, request=request)
            if user_ids is not None:
                updated = set_group_members(request.user, updated, user_ids, request=request)
        except DjangoValidationError as exc:
            return error_response("Validation failed.", errors=exc.message_dict, status=400)
        return success_response("User group updated.", TestUserGroupSerializer(updated).data)

    def delete(self, request, pk):
        group = get_object_or_404(TestUserGroup, pk=pk)
        group.soft_delete()
        record_audit(request.user, "user_group.deleted", "user_groups.TestUserGroup", group.pk,
                     f"Deleted group '{group.name}'", request=request)
        return success_response("User group deleted.")


class GroupMembersAPIView(APIView):
    """PUT /api/user-groups/<id>/members/ {"user_ids": [...]} — replaces membership."""
    permission_classes = [PlatformPermission]
    required_permission = "test_users.manage"

    def put(self, request, pk):
        group = get_object_or_404(TestUserGroup, pk=pk)
        serializer = serializers.Serializer(data=request.data)
        user_ids = request.data.get("user_ids")
        if not isinstance(user_ids, list):
            return error_response("Expected JSON body: {\"user_ids\": [...]}.", status=400)
        try:
            group = set_group_members(request.user, group, user_ids, request=request)
        except DjangoValidationError as exc:
            return error_response("Validation failed.", errors=exc.message_dict, status=400)
        return success_response("Group members updated.", TestUserGroupSerializer(group).data)
