"""BrowserTestResult serializers."""
from rest_framework import serializers

from .models import BrowserTestResult


class BrowserTestResultSerializer(serializers.ModelSerializer):
    environment_name = serializers.CharField(source="environment.name", read_only=True)
    test_user_code = serializers.CharField(source="test_user.employee_code", read_only=True, default=None)

    class Meta:
        model = BrowserTestResult
        fields = [
            "id", "environment", "environment_name", "test_user", "test_user_code", "browser",
            "headless", "url", "final_url", "page_title", "http_status", "status",
            "login_attempted", "login_ok", "navigation_ms", "dom_content_loaded_ms", "lcp_ms",
            "duration_ms", "failed_requests", "js_exceptions", "console_errors",
            "screenshot_path", "error_message", "created_at",
        ]
        read_only_fields = fields
