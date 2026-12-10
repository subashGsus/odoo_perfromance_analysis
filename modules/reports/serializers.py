"""TestReport serializers."""
from rest_framework import serializers

from .models import TestReport


class TestReportSerializer(serializers.ModelSerializer):
    report_type_display = serializers.CharField(source="get_report_type_display", read_only=True)
    filename = serializers.CharField(read_only=True)

    class Meta:
        model = TestReport
        fields = ["id", "execution", "report_type", "report_type_display", "format", "title",
                  "parameters", "file_path", "filename", "status", "error_message",
                  "generated_by", "created_at", "updated_at"]
        read_only_fields = fields
