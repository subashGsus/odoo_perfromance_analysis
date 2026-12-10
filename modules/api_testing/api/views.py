"""API test case APIs: CRUD + single/bulk run (approved cases only)."""
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.api_testing.models import APITestCase
from modules.api_testing.selectors import list_test_cases
from modules.api_testing.serializers import APITestCaseSerializer
from modules.api_testing.services.runner import run_test_case, run_test_cases
from modules.audit_logs.services.audit import record_audit
from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import error_response, success_response


class TestCaseListCreateAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "api_registry.view" if self.request.method == "GET" else "api_testing.run"
        return super().get_permissions()

    def get(self, request):
        qs = list_test_cases(environment_id=request.query_params.get("environment", ""),
                             search=request.query_params.get("q", ""))
        return EnvelopePagination().paginate_list(qs, APITestCaseSerializer, request, view=self)

    def post(self, request):
        serializer = APITestCaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        case = serializer.save()
        record_audit(request.user, "api_test_case.created", "api_testing.APITestCase", case.pk,
                     f"Created test case '{case.name}'", request=request)
        return success_response("Test case created.", APITestCaseSerializer(case).data, status=201)


class TestCaseDetailAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "api_registry.view" if self.request.method == "GET" else "api_testing.run"
        return super().get_permissions()

    def get(self, request, pk):
        case = get_object_or_404(APITestCase, pk=pk)
        return success_response("Test case fetched.", APITestCaseSerializer(case).data)

    def patch(self, request, pk):
        case = get_object_or_404(APITestCase, pk=pk)
        serializer = APITestCaseSerializer(case, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return success_response("Test case updated.", APITestCaseSerializer(case).data)

    def delete(self, request, pk):
        case = get_object_or_404(APITestCase, pk=pk)
        case.soft_delete()
        record_audit(request.user, "api_test_case.deleted", "api_testing.APITestCase", case.pk,
                     f"Deleted '{case.name}'", request=request)
        return success_response("Test case deleted.")


class TestCaseRunAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "api_testing.run"

    def post(self, request, pk):
        case = get_object_or_404(APITestCase, pk=pk)
        if not case.is_active:
            return error_response("Test case is inactive.", status=400)
        result = run_test_case(request.user, case, request=request)
        return success_response("Test case executed.", result)


class TestCaseBulkRunAPIView(APIView):
    """POST {"case_ids": [...], "concurrency": 1} — runs approved active cases."""
    permission_classes = [PlatformPermission]
    required_permission = "api_testing.run"

    def post(self, request):
        ids = request.data.get("case_ids")
        if not isinstance(ids, list) or not ids:
            return error_response("Expected non-empty 'case_ids' list.", status=400)
        cases = list(APITestCase.objects.filter(pk__in=ids, is_active=True, is_deleted=False))
        if not cases:
            return error_response("No active test cases found for the given ids.", status=400)
        concurrency = request.data.get("concurrency", 1)
        try:
            concurrency = int(concurrency)
        except (TypeError, ValueError):
            return error_response("'concurrency' must be an integer.", status=400)
        results = run_test_cases(request.user, cases, concurrency=concurrency, request=request)
        passed = sum(1 for r in results if r and r["ok"])
        return success_response(
            f"Bulk run finished: {passed}/{len(results)} passed.",
            {"passed": passed, "failed": len(results) - passed, "results": results})
