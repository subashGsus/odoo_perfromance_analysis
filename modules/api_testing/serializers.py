"""APITestCase serializers."""
from rest_framework import serializers

from .models import APITestCase


class APITestCaseSerializer(serializers.ModelSerializer):
    endpoint_label = serializers.CharField(source="endpoint.__str__", read_only=True)
    environment_name = serializers.CharField(source="environment.name", read_only=True)
    test_user_code = serializers.CharField(source="test_user.employee_code", read_only=True, default=None)

    class Meta:
        model = APITestCase
        fields = [
            "id", "name", "environment", "environment_name", "endpoint", "endpoint_label",
            "test_user", "test_user_code", "headers", "query_params", "request_body",
            "expected_status", "timeout_seconds", "description", "is_active",
            "last_run_at", "last_status_code", "last_result", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "last_run_at", "last_status_code", "last_result",
                            "created_at", "updated_at"]

    def validate_endpoint(self, endpoint):
        if endpoint is not None and not endpoint.is_active:
            raise serializers.ValidationError(
                "Endpoint is inactive in the registry — activate it before binding a test case.")
        return endpoint
