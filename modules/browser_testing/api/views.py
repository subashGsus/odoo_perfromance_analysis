"""Browser testing APIs: list results + run a controlled sample."""
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.browser_testing.models import BrowserTestResult
from modules.browser_testing.selectors import list_browser_results
from modules.browser_testing.serializers import BrowserTestResultSerializer
from modules.browser_testing.services.runner import SUPPORTED_BROWSERS, run_browser_test
from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import error_response, success_response
from modules.environments.models import OdooEnvironment
from modules.test_users.models import TestUser


class BrowserResultListAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "executions.view"

    def get(self, request):
        qs = list_browser_results(environment_id=request.query_params.get("environment", ""),
                                  status=request.query_params.get("status", ""))
        return EnvelopePagination().paginate_list(qs, BrowserTestResultSerializer, request, view=self)


class BrowserRunAPIView(APIView):
    """POST {environment, test_user?, browser?, headless?, attempt_login?, navigate_paths?[]}"""
    permission_classes = [PlatformPermission]
    required_permission = "browser.run"

    def post(self, request):
        env_id = request.data.get("environment")
        if not env_id:
            return error_response("Expected {'environment': <uuid>}." , status=400)
        environment = get_object_or_404(OdooEnvironment, pk=env_id)
        browser_name = request.data.get("browser") or "chromium"
        if browser_name not in SUPPORTED_BROWSERS:
            return error_response(f"browser must be one of {SUPPORTED_BROWSERS}.", status=400)
        test_user = None
        if request.data.get("test_user"):
            test_user = get_object_or_404(TestUser, pk=request.data["test_user"])
        navigate_paths = request.data.get("navigate_paths") or ["/web"]
        if isinstance(navigate_paths, str):
            navigate_paths = [p.strip() for p in navigate_paths.split(",") if p.strip()]
        try:
            row = run_browser_test(
                request.user, environment, test_user=test_user, browser_name=browser_name,
                headless=bool(request.data.get("headless", True)),
                attempt_login=bool(request.data.get("attempt_login")),
                navigate_paths=navigate_paths, request=request)
        except ValueError as exc:
            return error_response(str(exc), status=400)
        return success_response(f"Browser sample finished: {row.status}.",
                                BrowserTestResultSerializer(row).data, status=201)
