"""Scenario APIs: CRUD + replace steps + duplicate (APIView only)."""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.audit_logs.services.audit import record_audit
from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import error_response, success_response
from modules.test_scenarios.models import TestScenario
from modules.test_scenarios.selectors import list_scenarios
from modules.test_scenarios.serializers import (
    ScenarioStepSerializer,
    TestScenarioSerializer,
    TestScenarioWriteSerializer,
)
from modules.test_scenarios.services.scenarios import (
    create_scenario,
    duplicate_scenario,
    replace_scenario_steps,
)


class ScenarioListCreateAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "scenarios.view" if self.request.method == "GET" else "scenarios.manage"
        return super().get_permissions()

    def get(self, request):
        qs = list_scenarios(environment_id=request.query_params.get("environment", ""),
                            module=request.query_params.get("module", ""),
                            search=request.query_params.get("q", ""))
        return EnvelopePagination().paginate_list(qs, TestScenarioSerializer, request, view=self)

    def post(self, request):
        serializer = TestScenarioWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        steps = data.pop("steps", [])
        raw_steps = []
        for step in steps:
            raw = dict(step)
            if raw.get("endpoint") is not None:
                raw["endpoint"] = raw["endpoint"].pk
            raw_steps.append(raw)
        try:
            scenario = create_scenario(request.user, steps=raw_steps, request=request, **data)
        except DjangoValidationError as exc:
            return error_response("Validation failed.", errors=exc.message_dict, status=400)
        return success_response("Scenario created.", TestScenarioSerializer(scenario).data, status=201)


class ScenarioDetailAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "scenarios.view" if self.request.method == "GET" else "scenarios.manage"
        return super().get_permissions()

    def get(self, request, pk):
        scenario = get_object_or_404(TestScenario, pk=pk)
        return success_response("Scenario fetched.", TestScenarioSerializer(scenario).data)

    def patch(self, request, pk):
        scenario = get_object_or_404(TestScenario, pk=pk)
        serializer = TestScenarioWriteSerializer(scenario, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        steps = data.pop("steps", None)
        for field, value in data.items():
            setattr(scenario, field, value)
        scenario.save()
        if steps is not None:
            raw_steps = []
            for step in steps:
                raw = dict(step)
                if raw.get("endpoint") is not None:
                    raw["endpoint"] = raw["endpoint"].pk
                raw_steps.append(raw)
            try:
                scenario = replace_scenario_steps(request.user, scenario, raw_steps, request=request)
            except DjangoValidationError as exc:
                return error_response("Validation failed.", errors=exc.message_dict, status=400)
        return success_response("Scenario updated.", TestScenarioSerializer(scenario).data)

    def delete(self, request, pk):
        scenario = get_object_or_404(TestScenario, pk=pk)
        scenario.soft_delete()
        record_audit(request.user, "scenario.deleted", "test_scenarios.TestScenario", scenario.pk,
                     f"Deleted scenario '{scenario.name}'", request=request)
        return success_response("Scenario deleted.")


class ScenarioStepsAPIView(APIView):
    """PUT {"steps": [...]} — atomically replace all steps."""
    permission_classes = [PlatformPermission]
    required_permission = "scenarios.manage"

    def put(self, request, pk):
        scenario = get_object_or_404(TestScenario, pk=pk)
        serializer = ScenarioStepSerializer(data=request.data.get("steps", []), many=True)
        serializer.is_valid(raise_exception=True)
        raw_steps = []
        for step in serializer.validated_data:
            raw = dict(step)
            if raw.get("endpoint") is not None:
                raw["endpoint"] = raw["endpoint"].pk
            raw_steps.append(raw)
        try:
            scenario = replace_scenario_steps(request.user, scenario, raw_steps, request=request)
        except DjangoValidationError as exc:
            return error_response("Validation failed.", errors=exc.message_dict, status=400)
        return success_response("Scenario steps replaced.", TestScenarioSerializer(scenario).data)


class ScenarioDuplicateAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "scenarios.manage"

    def post(self, request, pk):
        scenario = get_object_or_404(TestScenario, pk=pk)
        copy = duplicate_scenario(request.user, scenario, request=request)
        return success_response("Scenario duplicated.", TestScenarioSerializer(copy).data, status=201)
