"""User-group serializers."""
from rest_framework import serializers

from .models import TestUserGroup


class TestUserGroupSerializer(serializers.ModelSerializer):
    environment_name = serializers.CharField(source="environment.name", read_only=True)
    user_count = serializers.SerializerMethodField()
    active_user_count = serializers.SerializerMethodField()

    class Meta:
        model = TestUserGroup
        fields = ["id", "environment", "environment_name", "name", "description", "modules",
                  "is_active", "user_count", "active_user_count", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def _count(self, obj, active_only):
        cached = getattr(obj, "active_user_count", None) if active_only else getattr(obj, "user_count", None)
        if isinstance(cached, int):
            return cached
        qs = obj.users.filter(is_deleted=False)
        return qs.filter(is_active=True).count() if active_only else qs.count()

    def get_user_count(self, obj):
        return self._count(obj, active_only=False)

    def get_active_user_count(self, obj):
        return self._count(obj, active_only=True)


class TestUserGroupWriteSerializer(serializers.ModelSerializer):
    user_ids = serializers.ListField(child=serializers.UUIDField(), required=False, write_only=True)

    class Meta:
        model = TestUserGroup
        fields = ["environment", "name", "description", "modules", "is_active", "user_ids"]
