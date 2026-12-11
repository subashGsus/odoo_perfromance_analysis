"""Scenario + steps business logic (create, replace steps atomically, duplicate)."""
from django.core.exceptions import ValidationError
from django.db import transaction

from modules.api_registry.models import APIEndpoint
from modules.audit_logs.services.audit import record_audit
from modules.test_scenarios.models import ScenarioStep, TestScenario

METHODS = ("GET", "POST", "PATCH", "PUT", "DELETE")


def normalize_steps(steps_data):
    """Validate raw step dicts; return normalized list (orders renumbered 1..n)."""
    if steps_data is None:
        return []
    normalized = []
    for position, raw in enumerate(steps_data, start=1):
        if not isinstance(raw, dict):
            raise ValidationError({"steps": [f"Step {position} must be an object."]})
        endpoint = raw.get("endpoint")
        custom_path = (raw.get("custom_path") or "").strip()
        method = (raw.get("method") or "GET").upper()
        if method not in METHODS:
            raise ValidationError({"steps": [f"Step {position}: method must be one of {METHODS}."]})
        if endpoint is not None and not isinstance(endpoint, APIEndpoint):
            endpoint = APIEndpoint.objects.filter(pk=endpoint, is_deleted=False).first()
            if endpoint is None and raw.get("endpoint"):
                raise ValidationError({"steps": [f"Step {position}: endpoint not found."]})
        if endpoint is None and not custom_path:
            raise ValidationError({"steps": [f"Step {position}: endpoint or custom_path is required."]})
        if endpoint is not None and custom_path:
            custom_path = ""  # endpoint wins; path is authoritative in the registry
        normalized.append({
            "order": position,
            "step_name": (raw.get("step_name") or "").strip(),
            "endpoint": endpoint,
            "custom_path": custom_path,
            "method": method,
            "payload_template": raw.get("payload_template") or raw.get("payload") or {},
            "query_params": raw.get("query_params") or raw.get("query") or {},
            "expected_status": int(raw.get("expected_status") or 200),
            "wait_seconds_after": float(raw.get("wait_seconds_after") or 0),
            "weight": int(raw.get("weight") or 1),
            "enabled": bool(raw.get("enabled", True)),
        })
    return normalized


def _bulk_create_steps(scenario, normalized):
    ScenarioStep.objects.bulk_create([
        ScenarioStep(scenario=scenario, **step) for step in normalized
    ])


@transaction.atomic
def create_scenario(actor, *, name, environment=None, module="HRMS", execution_type="sequential",
                    description="", is_active=True, is_preset=False, steps=None, request=None):
    scenario = TestScenario.objects.create(
        name=name, environment=environment, module=module, execution_type=execution_type,
        description=description, is_active=is_active, is_preset=is_preset)
    normalized = normalize_steps(steps or [])
    if normalized:
        _bulk_create_steps(scenario, normalized)
    record_audit(actor, "scenario.created", "test_scenarios.TestScenario", scenario.pk,
                 f"Created scenario '{name}' ({module}, {len(normalized)} steps)", request=request)
    return scenario


@transaction.atomic
def replace_scenario_steps(actor, scenario, steps_data, request=None):
    normalized = normalize_steps(steps_data)
    scenario.steps.all().delete()
    if normalized:
        _bulk_create_steps(scenario, normalized)
    record_audit(actor, "scenario.steps_updated", "test_scenarios.TestScenario", scenario.pk,
                 f"Scenario '{scenario.name}' steps replaced ({len(normalized)} steps)", request=request)
    return scenario


@transaction.atomic
def duplicate_scenario(actor, scenario, request=None):
    copy = TestScenario.objects.create(
        name=f"{scenario.name} (copy)", environment=scenario.environment,
        module=scenario.module, execution_type=scenario.execution_type,
        description=scenario.description, is_preset=False, is_active=scenario.is_active)
    steps = [{
        "step_name": step.step_name, "endpoint": step.endpoint,
        "custom_path": step.custom_path, "method": step.method,
        "payload_template": step.payload_template, "query_params": step.query_params,
        "expected_status": step.expected_status, "wait_seconds_after": step.wait_seconds_after,
        "weight": step.weight, "enabled": step.enabled,
    } for step in scenario.steps.all()]
    normalized = normalize_steps(steps)
    if normalized:
        _bulk_create_steps(copy, normalized)
    record_audit(actor, "scenario.duplicated", "test_scenarios.TestScenario", copy.pk,
                 f"Duplicated scenario '{scenario.name}'", request=request)
    return copy
