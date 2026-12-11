"""Execution serializers."""
from rest_framework import serializers

from .models import TestExecution, TestExecutionLog


class TestExecutionSerializer(serializers.ModelSerializer):
    class Meta:
        model = TestExecution
        fields = [
            "id", "configuration", "config_snapshot", "status", "planned_users",
            "spawned_users", "authenticated_users", "login_success", "login_failures",
            "total_requests", "total_errors", "started_at", "finished_at",
            "stop_requested_at", "locust_pid", "run_dir", "error_message",
            "created_at", "updated_at",
        ]
        read_only_fields = fields


class TestExecutionLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = TestExecutionLog
        fields = ["id", "level", "message", "metadata", "created_at"]
        read_only_fields = fields
