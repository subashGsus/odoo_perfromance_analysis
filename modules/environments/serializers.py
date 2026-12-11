"""Environment serializers."""
from rest_framework import serializers

from .models import OdooEnvironment


class OdooEnvironmentSerializer(serializers.ModelSerializer):
    is_production = serializers.BooleanField(read_only=True)

    class Meta:
        model = OdooEnvironment
        fields = [
            "id", "name", "project", "base_url", "odoo_version", "edition", "db_name",
            "env_type", "default_auth_type", "is_active", "connection_status",
            "last_tested_at", "is_production", "notes", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "connection_status", "last_tested_at", "created_at", "updated_at"]


class OdooEnvironmentWriteSerializer(OdooEnvironmentSerializer):
    class Meta(OdooEnvironmentSerializer.Meta):
        read_only_fields = ["id", "connection_status", "last_tested_at", "created_at", "updated_at"]

    def validate_base_url(self, value):
        return value.rstrip("/")

    def validate_name(self, value):
        qs = OdooEnvironment.all_objects.filter(name__iexact=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("An environment with this name already exists.")
        return value
