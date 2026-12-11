"""TestConfiguration serializers."""
from rest_framework import serializers

from .models import TestConfiguration


class TestConfigurationSerializer(serializers.ModelSerializer):
    environment_name = serializers.CharField(source="environment.name", read_only=True)
    scenario_name = serializers.CharField(source="scenario.name", read_only=True, default=None)
    user_group_names = serializers.SerializerMethodField()

    class Meta:
        model = TestConfiguration
        fields = [
            "id", "name", "environment", "environment_name", "scenario", "scenario_name",
            "user_groups", "user_group_names", "user_count", "spawn_rate", "duration_seconds",
            "think_time_min", "think_time_max", "timeout_seconds", "auth_type_override",
            "locustfile", "is_active", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_user_group_names(self, obj):
        return list(obj.user_groups.values_list("name", flat=True))


class TestConfigurationWriteSerializer(serializers.ModelSerializer):
    user_group_ids = serializers.ListField(child=serializers.UUIDField(), required=False, write_only=True)

    class Meta:
        model = TestConfiguration
        fields = [
            "name", "environment", "scenario", "user_group_ids", "user_count", "spawn_rate",
            "duration_seconds", "think_time_min", "think_time_max", "timeout_seconds",
            "auth_type_override", "locustfile", "is_active",
        ]
