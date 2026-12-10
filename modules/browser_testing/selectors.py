"""Read-side queries for browser results."""
from modules.browser_testing.models import BrowserTestResult


def list_browser_results(environment_id=None, status=""):
    qs = BrowserTestResult.objects.select_related("environment", "test_user").all()
    if environment_id:
        qs = qs.filter(environment_id=environment_id)
    if status:
        qs = qs.filter(status=status)
    return qs.order_by("-created_at")
