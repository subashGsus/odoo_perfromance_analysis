"""API registry APIs + discovery endpoints (APIView classes only)."""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.api_registry.models import APIEndpoint
from modules.api_registry.selectors import list_endpoints
from modules.api_registry.serializers import APIEndpointSerializer
from modules.api_registry.services.discovery import (
    discover_from_source,
    import_openapi_json,
)
from modules.api_registry.services.endpoints import create_endpoint, update_endpoint
from modules.audit_logs.services.audit import record_audit
from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import error_response, success_response
from modules.environments.models import OdooEnvironment


def _is_active_param(request):
    if "is_active" not in request.query_params:
        return None
    return request.query_params.get("is_active", "").lower() in ("1", "true", "yes")


class EndpointListCreateAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "api_registry.view" if self.request.method == "GET" else "api_registry.manage"
        return super().get_permissions()

    def get(self, request):
        qs = list_endpoints(
            environment_id=request.query_params.get("environment", ""),
            module=request.query_params.get("module", ""),
            method=request.query_params.get("method", ""),
            source=request.query_params.get("source", ""),
            is_active=_is_active_param(request),
            search=request.query_params.get("q", ""),
        )
        return EnvelopePagination().paginate_list(qs, APIEndpointSerializer, request, view=self)

    def post(self, request):
        serializer = APIEndpointSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            endpoint = create_endpoint(request.user, request=request, **serializer.validated_data)
        except DjangoValidationError as exc:
            return error_response("Validation failed.", errors=exc.message_dict, status=400)
        return success_response("Endpoint registered.", APIEndpointSerializer(endpoint).data, status=201)


class EndpointDetailAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "api_registry.view" if self.request.method == "GET" else "api_registry.manage"
        return super().get_permissions()

    def get(self, request, pk):
        endpoint = get_object_or_404(APIEndpoint, pk=pk)
        return success_response("Endpoint fetched.", APIEndpointSerializer(endpoint).data)

    def patch(self, request, pk):
        endpoint = get_object_or_404(APIEndpoint, pk=pk)
        serializer = APIEndpointSerializer(endpoint, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            updated = update_endpoint(request.user, endpoint, data=serializer.validated_data, request=request)
        except DjangoValidationError as exc:
            return error_response("Validation failed.", errors=exc.message_dict, status=400)
        return success_response("Endpoint updated.", APIEndpointSerializer(updated).data)

    def delete(self, request, pk):
        endpoint = get_object_or_404(APIEndpoint, pk=pk)
        endpoint.soft_delete()
        record_audit(request.user, "api_endpoint.deleted", "api_registry.APIEndpoint", endpoint.pk,
                     f"Deleted {endpoint.method} {endpoint.path}", request=request)
        return success_response("Endpoint deleted.")


class EndpointToggleActiveAPIView(APIView):
    """POST activate/deactivate a registry endpoint (discovered drafts, deploy routes)."""
    permission_classes = [PlatformPermission]
    required_permission = "api_registry.manage"

    def post(self, request, pk):
        endpoint = get_object_or_404(APIEndpoint, pk=pk)
        target = request.data.get("is_active")
        endpoint.is_active = bool(target) if isinstance(target, bool) else (not endpoint.is_active)
        endpoint.save(update_fields=["is_active", "updated_at"])
        record_audit(request.user, "api_endpoint.toggled_active", "api_registry.APIEndpoint", endpoint.pk,
                     f"{endpoint.method} {endpoint.path} active={endpoint.is_active}", request=request)
        return success_response("Endpoint updated.", APIEndpointSerializer(endpoint).data)


class DiscoveryScanAPIView(APIView):
    """POST {path: server_directory, environment?: uuid} — static @http.route scan (drafts)."""
    permission_classes = [PlatformPermission]
    required_permission = "api_registry.manage"

    def post(self, request):
        path = (request.data.get("path") or "").strip()
        if not path:
            return error_response("A server-side directory 'path' is required.", status=400)
        environment = None
        if request.data.get("environment"):
            environment = get_object_or_404(OdooEnvironment, pk=request.data["environment"])
        result = discover_from_source(path, environment=environment)
        record_audit(request.user, "api_registry.discovered", "api_registry.APIEndpoint", "",
                     f"Static discovery from {path}: {result}", request=request)
        return success_response("Discovery scan complete (drafts are inactive until activated).", result)


class DiscoveryOpenAPIAPIView(APIView):
    """POST multipart file (OpenAPI JSON) + optional environment uuid."""
    permission_classes = [PlatformPermission]
    required_permission = "api_registry.manage"

    def post(self, request):
        uploaded = request.FILES.get("file")
        if uploaded is None:
            return error_response("An OpenAPI JSON 'file' is required.", status=400)
        environment = None
        if request.data.get("environment"):
            environment = get_object_or_404(OdooEnvironment, pk=request.data["environment"])
        try:
            result = import_openapi_json(uploaded.read(), environment=environment, filename=uploaded.name)
        except ValueError as exc:
            return error_response("OpenAPI import failed.", errors={"detail": str(exc)}, status=400)
        return success_response("OpenAPI import complete (drafts inactive).", result)
