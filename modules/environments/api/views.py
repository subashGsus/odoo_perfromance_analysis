"""Environment APIs (APIView classes only)."""
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.audit_logs.services.audit import record_audit
from modules.core.permissions import PlatformPermission
from modules.core.responses import error_response, success_response
from modules.environments.models import OdooEnvironment
from modules.environments.selectors import list_environments
from modules.environments.serializers import OdooEnvironmentSerializer, OdooEnvironmentWriteSerializer


class EnvironmentListCreateAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "environments.view" if self.request.method == "GET" else "environments.manage"
        return super().get_permissions()

    def get(self, request):
        qs = list_environments(
            search=request.query_params.get("q", ""),
            env_type=request.query_params.get("env_type", ""),
            is_active=(request.query_params.get("is_active") == "true") if "is_active" in request.query_params else None,
        )
        from modules.core.pagination import EnvelopePagination

        return EnvelopePagination().paginate_list(qs, OdooEnvironmentSerializer, request, view=self)

    def post(self, request):
        serializer = OdooEnvironmentWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        env = serializer.save()
        record_audit(request.user, "environment.created", "environments.OdooEnvironment", env.pk,
                     f"Created environment '{env.name}' ({env.base_url})", request=request)
        return success_response("Environment created.", OdooEnvironmentSerializer(env).data, status=201)


class EnvironmentDetailAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "environments.view" if self.request.method == "GET" else "environments.manage"
        return super().get_permissions()

    def get(self, request, pk):
        env = get_object_or_404(OdooEnvironment, pk=pk)
        return success_response("Environment fetched.", OdooEnvironmentSerializer(env).data)

    def patch(self, request, pk):
        env = get_object_or_404(OdooEnvironment, pk=pk)
        serializer = OdooEnvironmentWriteSerializer(env, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        record_audit(request.user, "environment.updated", "environments.OdooEnvironment", env.pk,
                     f"Updated environment '{env.name}'", request=request)
        return success_response("Environment updated.", OdooEnvironmentSerializer(env).data)

    def delete(self, request, pk):
        env = get_object_or_404(OdooEnvironment, pk=pk)
        env.soft_delete()
        record_audit(request.user, "environment.deleted", "environments.OdooEnvironment", env.pk,
                     f"Deleted environment '{env.name}'", request=request)
        return success_response("Environment deleted.")
