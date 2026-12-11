"""PerformanceIssue serializers."""
from rest_framework import serializers

from .models import PerformanceIssue


class PerformanceIssueSerializer(serializers.ModelSerializer):
    execution_status = serializers.CharField(source="execution.status", read_only=True)
    config_name = serializers.SerializerMethodField()

    class Meta:
        model = PerformanceIssue
        fields = ["id", "execution", "execution_status", "config_name", "rule", "severity",
                  "title", "endpoint_label", "module", "evidence", "possible_cause",
                  "recommendation", "created_at", "updated_at"]
        read_only_fields = fields

    def get_config_name(self, obj):
        snapshot = obj.execution.config_snapshot or {}
        return snapshot.get("configuration_name") or ""
