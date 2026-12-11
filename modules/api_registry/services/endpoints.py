"""Endpoint create/update with duplicate guard (same env+method+path)."""
from django.core.exceptions import ValidationError
from django.db import transaction

from modules.audit_logs.services.audit import record_audit
from modules.api_registry.models import APIEndpoint


def _duplicate_qs(environment, method, path, exclude_pk=None):
    qs = APIEndpoint.objects.filter(method=method, path=path, is_deleted=False)
    qs = qs.filter(environment=environment) if environment else qs.filter(environment__isnull=True)
    return qs.exclude(pk=exclude_pk) if exclude_pk else qs


@transaction.atomic
def create_endpoint(actor, *, environment, name, module, path, method, auth_method="employee_token",
                    headers=None, query_params=None, request_body=None, expected_response=None,
                    expected_status=200, timeout_seconds=10.0, allowed_roles=None,
                    description="", is_active=True, source="manual", requires_odoo_deployment=False,
                    request=None):
    path = (path or "").strip()
    if not path.startswith("/"):
        raise ValidationError({"path": ["Path must start with '/'."]})
    if _duplicate_qs(environment, method.upper(), path).exists():
        raise ValidationError({"path": ["An endpoint with this method+path already exists for this environment."]})
    endpoint = APIEndpoint.objects.create(
        environment=environment, name=name, module=module, path=path, method=method.upper(),
        auth_method=auth_method, headers=headers or {}, query_params=query_params or {},
        request_body=request_body or {}, expected_response=expected_response or {},
        expected_status=expected_status, timeout_seconds=timeout_seconds,
        allowed_roles=allowed_roles or [], description=description, is_active=is_active,
        source=source, requires_odoo_deployment=requires_odoo_deployment)
    record_audit(actor, "api_endpoint.created", "api_registry.APIEndpoint", endpoint.pk,
                 f"Registered {method.upper()} {path} ({name})", request=request)
    return endpoint


@transaction.atomic
def update_endpoint(actor, endpoint, *, data, request=None):
    method = data.get("method", endpoint.method).upper()
    path = (data.get("path", endpoint.path))
    if _duplicate_qs(endpoint.environment, method, path, exclude_pk=endpoint.pk).exists():
        raise ValidationError({"path": ["An endpoint with this method+path already exists for this environment."]})
    for field in ("name", "module", "path", "method", "auth_method", "headers", "query_params",
                  "request_body", "expected_response", "expected_status", "timeout_seconds",
                  "allowed_roles", "description", "is_active", "requires_odoo_deployment"):
        if field in data:
            setattr(endpoint, field, data[field].upper() if field == "method" else data[field])
    endpoint.save()
    record_audit(actor, "api_endpoint.updated", "api_registry.APIEndpoint", endpoint.pk,
                 f"Updated {endpoint.method} {endpoint.path}", request=request)
    return endpoint
