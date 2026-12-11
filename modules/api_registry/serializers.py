"""APIEndpoint serializers."""
from rest_framework import serializers

from .models import APIEndpoint


class APIEndpointSerializer(serializers.ModelSerializer):
    environment_name = serializers.CharField(source="environment.name", read_only=True, default=None)

    class Meta:
        model = APIEndpoint
        fields = [
            "id", "environment", "environment_name", "name", "module", "path", "method",
            "auth_method", "headers", "query_params", "request_body", "expected_response",
            "expected_status", "timeout_seconds", "allowed_roles", "description", "source",
            "is_active", "requires_odoo_deployment", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "source", "created_at", "updated_at"]
