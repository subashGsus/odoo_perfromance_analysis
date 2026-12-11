"""Accounts serializers (validation + API representations)."""
from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import Role

User = get_user_model()


class RoleSerializer(serializers.ModelSerializer):
    permission_codenames = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = ["id", "name", "slug", "description", "permission_codenames"]

    def get_permission_codenames(self, obj):
        return sorted(obj.permissions.values_list("codename", flat=True))


class ApplicationUserSerializer(serializers.ModelSerializer):
    role = RoleSerializer(read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name",
                  "phone", "is_active", "is_superuser", "date_joined", "role"]
        read_only_fields = fields
