"""Connection serializers — credentials are write-only, reads are masked."""
from rest_framework import serializers

from .models import AuthenticationConfiguration, OdooConnection


class AuthenticationConfigurationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuthenticationConfiguration
        fields = ["id", "environment", "auth_type", "display_name", "login_endpoint",
                  "me_endpoint", "token_header", "config", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class OdooConnectionSerializer(serializers.ModelSerializer):
    credential_set = serializers.BooleanField(read_only=True)
    effective_base_url = serializers.CharField(read_only=True)

    class Meta:
        model = OdooConnection
        fields = [
            "id", "environment", "name", "base_url", "effective_base_url", "auth_type",
            "auth_config", "probe_username", "credential_set", "credential_fingerprint",
            "timeout_seconds", "verify_tls", "is_default", "is_active",
            "last_test_status", "last_tested_at", "last_test_results", "notes",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "last_test_status", "last_tested_at", "last_test_results",
                            "created_at", "updated_at"]


class OdooConnectionWriteSerializer(serializers.ModelSerializer):
    credential = serializers.CharField(write_only=True, required=False, allow_blank=True,
                                       style={"input_type": "password"})

    class Meta:
        model = OdooConnection
        fields = ["environment", "name", "base_url", "auth_type", "auth_config", "probe_username",
                  "credential", "timeout_seconds", "verify_tls", "is_default", "is_active", "notes"]

    def validate_base_url(self, value):
        return value.rstrip("/") if value else value
