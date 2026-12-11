"""Connection + auth-configuration APIs, incl. the real-auth connection test."""
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.audit_logs.services.audit import record_audit
from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import success_response
from modules.odoo_connections.models import AuthenticationConfiguration, OdooConnection
from modules.odoo_connections.selectors import list_auth_configurations, list_connections
from modules.odoo_connections.serializers import (
    AuthenticationConfigurationSerializer,
    OdooConnectionSerializer,
    OdooConnectionWriteSerializer,
)
from modules.odoo_connections.services.connection_test import run_connection_test
from modules.odoo_connections.services.connections import create_connection, update_connection


class ConnectionListCreateAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "environments.view" if self.request.method == "GET" else "connections.manage"
        return super().get_permissions()

    def get(self, request):
        qs = list_connections(environment_id=request.query_params.get("environment", ""),
                              search=request.query_params.get("q", ""))
        return EnvelopePagination().paginate_list(qs, OdooConnectionSerializer, request, view=self)

    def post(self, request):
        serializer = OdooConnectionWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        credential = data.pop("credential", "")
        connection = create_connection(
            request.user, data.pop("environment"), credential=credential, request=request, **data)
        return success_response("Connection created.", OdooConnectionSerializer(connection).data, status=201)


class ConnectionDetailAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "environments.view" if self.request.method == "GET" else "connections.manage"
        return super().get_permissions()

    def get(self, request, pk):
        connection = get_object_or_404(OdooConnection, pk=pk)
        return success_response("Connection fetched.", OdooConnectionSerializer(connection).data)

    def patch(self, request, pk):
        connection = get_object_or_404(OdooConnection, pk=pk)
        serializer = OdooConnectionWriteSerializer(connection, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        credential = data.pop("credential", None)
        updated = update_connection(request.user, connection, data=data,
                                    credential=credential or None, request=request)
        return success_response("Connection updated.", OdooConnectionSerializer(updated).data)

    def delete(self, request, pk):
        connection = get_object_or_404(OdooConnection, pk=pk)
        connection.soft_delete()
        record_audit(request.user, "connection.deleted", "odoo_connections.OdooConnection", connection.pk,
                     f"Deleted connection '{connection.name}'", request=request)
        return success_response("Connection deleted.")


class ConnectionTestAPIView(APIView):
    """POST /api/connections/<id>/test-connection/ — 6 probes incl. REAL authentication."""
    permission_classes = [PlatformPermission]
    required_permission = "environments.test_connection"

    def post(self, request, pk):
        connection = get_object_or_404(OdooConnection, pk=pk)
        results = run_connection_test(connection, actor=request.user, request=request)
        status = 200 if results["overall"] == "passed" else 200  # test ran; outcome is in data
        return success_response(
            f"Connection test {results['overall']} for '{connection.name}'.",
            {"connection_id": str(connection.pk), "results": results}, status=status)


class AuthConfigurationListCreateAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "environments.view" if self.request.method == "GET" else "connections.manage"
        return super().get_permissions()

    def get(self, request):
        qs = list_auth_configurations(environment_id=request.query_params.get("environment", ""))
        return EnvelopePagination().paginate_list(
            qs, AuthenticationConfigurationSerializer, request, view=self)

    def post(self, request):
        serializer = AuthenticationConfigurationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return success_response("Auth configuration created.", serializer.data, status=201)


class AuthConfigurationDetailAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "environments.view" if self.request.method == "GET" else "connections.manage"
        return super().get_permissions()

    def get(self, request, pk):
        config = get_object_or_404(AuthenticationConfiguration, pk=pk)
        return success_response("Auth configuration fetched.", AuthenticationConfigurationSerializer(config).data)

    def patch(self, request, pk):
        config = get_object_or_404(AuthenticationConfiguration, pk=pk)
        serializer = AuthenticationConfigurationSerializer(config, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return success_response("Auth configuration updated.", serializer.data)
