"""Build the Locust run manifest (credentials only in this transient file).

Resolved auth type: config override → manufacturing/web_session for the
manufacturing locustfile → environment default. Stage-5 runner supports
employee_token + web_session; other types fail fast with a clear error.
"""
from django.core.exceptions import ValidationError

from modules.odoo_connections.services.credentials import decrypt_credential
from modules.test_execution.models import ExecutionStatus  # noqa: F401  (re-export convenience)

SUPPORTED_AUTH = ("employee_token", "web_session")


def resolve_auth_type(configuration):
    if configuration.auth_type_override:
        return configuration.auth_type_override
    if configuration.locustfile == "manufacturing":
        return "web_session"
    scenario = configuration.scenario
    if scenario is not None and scenario.module == "Manufacturing":
        return "web_session"
    return configuration.environment.default_auth_type or "employee_token"


def _step_dict(step):
    endpoint = step.endpoint
    return {
        "order": step.order, "name": step.step_name or f"step_{step.order}",
        "method": step.method,
        "path": endpoint.path if endpoint else step.custom_path,
        "module": endpoint.module if endpoint else "",
        "payload_template": step.payload_template or {},
        "query_params": step.query_params or {},
        "expected_status": step.expected_status,
        "wait_seconds_after": step.wait_seconds_after,
        "weight": step.weight, "enabled": step.enabled,
    }


def _auth_block(configuration, auth_type, steps):
    login_step = next((s for s in steps if s["path"].rstrip("/").endswith("/auth/login")
                       or s["path"] == "/web/login"), None)
    logout_step = next((s for s in steps if "logout" in s["path"].lower()), None)
    if auth_type == "web_session":
        return {
            "login_path": (login_step or {}).get("path") or "/web/login",
            "logout_path": (logout_step or {}).get("path") or "/web/session/logout",
        }
    return {
        "login_path": (login_step or {}).get("path") or "/api/v1/hrms/auth/login",
        "login_payload": (login_step or {}).get("payload_template")
                         or {"employee_code": "{{employee_code}}", "password": "{{password}}"},
        "logout_path": (logout_step or {}).get("path") or "/api/v1/hrms/auth/logout",
    }


def build_manifest(configuration, users):
    auth_type = resolve_auth_type(configuration)
    if auth_type not in SUPPORTED_AUTH:
        raise ValidationError({
            "auth_type": [f"Stage 5 runner supports {SUPPORTED_AUTH}; '{auth_type}' is not runnable yet "
                          "(available via API Testing)."]})
    scenario = configuration.scenario
    steps = []
    if scenario is not None:
        steps = [_step_dict(s) for s in scenario.steps.filter(enabled=True, is_deleted=False).order_by("order")]
    if not steps:
        raise ValidationError({"scenario": ["Scenario has no enabled steps."]})

    manifest_users = []
    for user in users:
        manifest_users.append({
            "employee_code": user.employee_code,
            "username": user.username or user.employee_code,
            "password": decrypt_credential(user.credential_encrypted),
            "role": user.role,
        })
    return {
        "base_url": configuration.environment.base_url.rstrip("/"),
        "auth_type": auth_type,
        "user_class": "manufacturing" if auth_type == "web_session" else "hrms_employee",
        "locustfile": configuration.locustfile,
        "scenario_name": scenario.name if scenario else "",
        "execution_type": scenario.execution_type if scenario else "sequential",
        "timeout_seconds": configuration.timeout_seconds,
        "think_min": configuration.think_time_min,
        "think_max": configuration.think_time_max,
        "users": manifest_users,
        "steps": steps,
        "auth": _auth_block(configuration, auth_type, steps),
    }
