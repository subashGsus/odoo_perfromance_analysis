"""Scenario serializers (steps nested)."""
from rest_framework import serializers

from .models import ScenarioStep, TestScenario


class ScenarioStepSerializer(serializers.ModelSerializer):
    endpoint_label = serializers.CharField(source="endpoint.__str__", read_only=True, default=None)

    class Meta:
        model = ScenarioStep
        fields = ["id", "order", "step_name", "endpoint", "endpoint_label", "custom_path",
                  "method", "payload_template", "query_params", "expected_status",
                  "wait_seconds_after", "weight", "enabled"]
        read_only_fields = ["id"]


class TestScenarioSerializer(serializers.ModelSerializer):
    steps = ScenarioStepSerializer(many=True, read_only=True)
    environment_name = serializers.CharField(source="environment.name", read_only=True, default=None)
    step_count = serializers.SerializerMethodField()

    class Meta:
        model = TestScenario
        fields = ["id", "name", "environment", "environment_name", "module", "execution_type",
                  "description", "is_preset", "is_active", "steps", "step_count",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "is_preset", "created_at", "updated_at"]

    def get_step_count(self, obj):
        annotated = getattr(obj, "step_count", None)
        return annotated if isinstance(annotated, int) else obj.steps.count()


class TestScenarioWriteSerializer(serializers.ModelSerializer):
    steps = ScenarioStepSerializer(many=True, required=False)

    class Meta:
        model = TestScenario
        fields = ["name", "environment", "module", "execution_type", "description", "is_active", "steps"]
