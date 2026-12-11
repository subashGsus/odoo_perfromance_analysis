"""Test configuration APIs (APIView only)."""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.audit_logs.services.audit import record_audit
from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import error_response, success_response
from modules.load_testing.models import TestConfiguration
from modules.load_testing.selectors import list_configurations
from modules.load_testing.serializers import (
    TestConfigurationSerializer,
    TestConfigurationWriteSerializer,
)
from modules.test_execution.services.executions import validate_configuration


class ConfigurationListCreateAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "executions.view" if self.request.method == "GET" else "executions.create"
        return super().get_permissions()

    def get(self, request):
        qs = list_configurations(environment_id=request.query_params.get("environment", ""),
                                 search=request.query_params.get("q", ""))
        return EnvelopePagination().paginate_list(qs, TestConfigurationSerializer, request, view=self)

    def post(self, request):
        serializer = TestConfigurationWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        group_ids = data.pop("user_group_ids", [])
        config = TestConfiguration.objects.create(created_by=request.user, **data)
        if group_ids:
            config.user_groups.set(group_ids)
        try:
            validate_configuration(config)
        except DjangoValidationError as exc:
            config.delete()
            return error_response("Validation failed.", errors=exc.message_dict, status=400)
        record_audit(request.user, "test_configuration.created", "load_testing.TestConfiguration", config.pk,
                     f"Created configuration '{config.name}' ({config.user_count} VU)", request=request)
        return success_response("Test configuration created.",
                                TestConfigurationSerializer(config).data, status=201)


class ConfigurationDetailAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "executions.view" if self.request.method == "GET" else "executions.create"
        return super().get_permissions()

    def get(self, request, pk):
        config = get_object_or_404(TestConfiguration, pk=pk)
        return success_response("Configuration fetched.", TestConfigurationSerializer(config).data)

    def patch(self, request, pk):
        config = get_object_or_404(TestConfiguration, pk=pk)
        serializer = TestConfigurationWriteSerializer(config, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        group_ids = data.pop("user_group_ids", None)
        for field, value in data.items():
            setattr(config, field, value)
        config.save()
        if group_ids is not None:
            config.user_groups.set(group_ids)
        return success_response("Configuration updated.", TestConfigurationSerializer(config).data)

    def delete(self, request, pk):
        config = get_object_or_404(TestConfiguration, pk=pk)
        config.is_active = False
        config.save(update_fields=["is_active", "updated_at"])
        record_audit(request.user, "test_configuration.deactivated", "load_testing.TestConfiguration", config.pk,
                     f"Deactivated configuration '{config.name}'", request=request)
        return success_response("Configuration deactivated.")
