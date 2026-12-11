"""TestUser serializers — credential write-only, reads masked (set + fingerprint)."""
from rest_framework import serializers

from .models import TestUser


class TestUserSerializer(serializers.ModelSerializer):
    credential_set = serializers.BooleanField(read_only=True)
    environment_name = serializers.CharField(source="environment.name", read_only=True)

    class Meta:
        model = TestUser
        fields = [
            "id", "environment", "environment_name", "employee_code", "odoo_record_id",
            "username", "name", "email", "phone", "role", "department", "company", "branch",
            "category", "auth_type", "credential_set", "credential_fingerprint",
            "external_status", "source_file", "import_batch", "is_active",
            "session_status", "session_started_at", "session_expires_at",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "import_batch",
                            "session_status", "session_started_at", "session_expires_at"]


class TestUserWriteSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, allow_blank=True,
                                     style={"input_type": "password"})

    class Meta:
        model = TestUser
        fields = [
            "environment", "employee_code", "odoo_record_id", "username", "name", "email",
            "phone", "role", "department", "company", "branch", "category", "auth_type",
            "password", "is_active",
        ]
