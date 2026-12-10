"""API test runner: single/bulk execution against APPROVED test cases only.

Auth: reuses Stage-3 adapters. Identity = case.test_user if set, else the
environment's default connection probe. Payload placeholders {{employee_code}},
{{password}}, {{date}} (today), {{month}}, {{year}}, {{leave_type_id}} and
{{expense_category_id}} (fetched live when the deployed endpoints answer)
are substituted per run. Responses are redacted (token/password/authorization
keys stripped) before storing/returning — secrets never persist in results.
"""
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone

import httpx

from modules.audit_logs.services.audit import record_audit
from modules.odoo_connections.models import AuthenticationConfiguration, OdooConnection
from modules.odoo_connections.services.adapters import AdapterError, get_adapter
from modules.odoo_connections.services.credentials import decrypt_credential

PLACEHOLDER_KEYS = ("employee_code", "password", "date", "month", "year",
                    "leave_type_id", "expense_category_id")


def substitute(value, context):
    if isinstance(value, str):
        out = value
        for key in PLACEHOLDER_KEYS:
            replacement = context.get(key)
            if replacement is not None:
                out = out.replace("{{" + key + "}}", str(replacement))
        return out
    if isinstance(value, dict):
        return {k: substitute(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(v, context) for v in value]
    return value


def redact(value, depth=0):
    if depth > 6:
        return "..."
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if str(key).lower() in ("token", "password", "authorization", "credential"):
                cleaned[key] = "***"
            else:
                cleaned[key] = redact(item, depth + 1)
        return cleaned
    if isinstance(value, list):
        return [redact(item, depth + 1) for item in value[:50]]
    return value


def _excerpt(resp):
    try:
        payload = resp.json()
        text = json.dumps(redact(payload), default=str)
    except ValueError:
        text = str(redact({"body": resp.text[:1200]}).get("body", ""))
        return text[:1200]
    return text[:1200]


def _default_connection(environment):
    return (OdooConnection.objects.filter(environment=environment, is_active=True, is_deleted=False)
            .filter(is_default=True).first()
            or OdooConnection.objects.filter(environment=environment, is_active=True, is_deleted=False).first())


def _adapter_config(environment, auth_type, connection):
    config = {}
    auth_config = None
    if connection is not None and connection.auth_type == auth_type:
        auth_config = connection.auth_config
    if auth_config is None:
        auth_config = AuthenticationConfiguration.objects.filter(
            environment=environment, auth_type=auth_type, is_active=True, is_deleted=False).first()
    if auth_config is not None:
        config.update(auth_config.config or {})
        if auth_config.login_endpoint:
            config["login_endpoint"] = auth_config.login_endpoint
        if auth_config.me_endpoint:
            config["me_endpoint"] = auth_config.me_endpoint
    return config


def _identity_for(case):
    if case.test_user_id:
        user = case.test_user
        identifier = user.username or user.employee_code
        return identifier, decrypt_credential(user.credential_encrypted), user.auth_type
    connection = _default_connection(case.environment)
    if connection and connection.probe_username:
        return connection.probe_username, decrypt_credential(connection.credential_encrypted), connection.auth_type
    return "", "", case.endpoint.auth_method


def _client_for(adapter, session):
    client = httpx.Client(
        base_url=adapter.base_url,
        timeout=httpx.Timeout(adapter.timeout, connect=min(5.0, adapter.timeout)),
        verify=adapter.verify_tls, follow_redirects=True, transport=adapter.transport)
    if session is not None:
        for name, value in (session.cookies or {}).items():
            client.cookies.set(name, value)
    return client


def _fetch_first_id(client, session, path, json_key):
    """Best-effort id lookup for {{leave_type_id}} / {{expense_category_id}} placeholders."""
    try:
        resp = client.get(path, headers=session.auth_headers() if session else {})
        if resp.status_code != 200:
            return None
        payload = resp.json()
        items = payload.get(json_key) or payload.get("balances") or payload.get("categories") or []
        if items and isinstance(items[0], dict):
            return items[0].get("id") or items[0].get("leave_type_id")
    except Exception:
        return None
    return None


def run_test_case(actor, case, request=None, transport=None):
    started = time.perf_counter()
    endpoint = case.endpoint
    result = {
        "case_id": str(case.pk), "case_name": case.name,
        "endpoint": f"{endpoint.method} {endpoint.path}",
        "ok": False, "status_code": None, "latency_ms": None,
        "error_kind": "business", "message": "", "response_excerpt": "",
        "run_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        if not endpoint.is_active:
            raise AdapterError("Registry endpoint is inactive — activate it before testing.", "config_missing")
        identifier, password, auth_type = _identity_for(case)
        if auth_type in ("", "none"):
            auth_type = case.environment.default_auth_type or "employee_token"
        connection = _default_connection(case.environment)
        base_url = connection.effective_base_url if connection else case.environment.base_url.rstrip("/")
        config = _adapter_config(case.environment, auth_type, connection)
        adapter = get_adapter(auth_type, base_url, config=config,
                              timeout=case.timeout_seconds,
                              verify_tls=connection.verify_tls if connection else True,
                              transport=transport)
        is_login_call = endpoint.path.rstrip("/").endswith("/auth/login")
        session = None
        if identifier and not is_login_call and endpoint.auth_method != "none":
            session = adapter.authenticate({"identifier": identifier, "password": password})

        today = date.today()
        context = {
            "employee_code": identifier, "password": password,
            "date": today.isoformat(), "month": today.month, "year": today.year,
            "leave_type_id": None, "expense_category_id": None,
        }
        merged_headers = {**endpoint.headers, **case.headers}
        merged_query = {**endpoint.query_params, **case.query_params}
        merged_body = case.request_body if case.request_body else endpoint.request_body
        blob = json.dumps({"h": merged_headers, "q": merged_query, "b": merged_body})
        if session is not None and ("{{leave_type_id}}" in blob or "{{expense_category_id}}" in blob):
            with _client_for(adapter, session) as probe_client:
                if "{{leave_type_id}}" in blob:
                    context["leave_type_id"] = (
                        _fetch_first_id(probe_client, session, "/api/v1/hrms/leaves/types", "leave_types")
                        or _fetch_first_id(probe_client, session, "/api/v1/hrms/leaves/balance", "balances"))
                if "{{expense_category_id}}" in blob:
                    context["expense_category_id"] = _fetch_first_id(
                        probe_client, session, "/api/v1/hrms/expense-categories", "categories")

        path = substitute(endpoint.path, context)
        body = substitute(merged_body, context)
        query = substitute(merged_query, context)
        headers = substitute(merged_headers, context)
        if session is not None:
            headers = {**session.auth_headers(), **headers}

        with _client_for(adapter, session) as client:
            resp = client.request(endpoint.method, path, json=body if endpoint.method in ("POST", "PATCH", "PUT") else None,
                                  params=query or None, headers=headers or None)
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        payload_ok = True
        try:
            payload = resp.json()
            if isinstance(payload, dict) and payload.get("status") == "error":
                payload_ok = False
        except ValueError:
            payload_ok = resp.status_code < 400
        result.update({
            "status_code": resp.status_code, "latency_ms": latency_ms,
            "ok": bool(resp.status_code == case.expected_status and payload_ok),
            "error_kind": "ok" if resp.status_code == case.expected_status and payload_ok
                          else ("business" if payload_ok else "business"),
            "message": f"HTTP {resp.status_code} (expected {case.expected_status})",
            "response_excerpt": _excerpt(resp),
        })
    except AdapterError as exc:
        result.update({"error_kind": exc.error_kind, "message": exc.message,
                       "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
    except httpx.TimeoutException as exc:
        result.update({"error_kind": "timeout", "message": f"Timeout: {exc}",
                       "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
    except httpx.HTTPError as exc:
        result.update({"error_kind": "connect", "message": f"{type(exc).__name__}: {exc}",
                       "latency_ms": round((time.perf_counter() - started) * 1000, 1)})

    case.last_run_at = datetime.now(timezone.utc)
    case.last_status_code = result["status_code"]
    case.last_result = result
    case.save(update_fields=["last_run_at", "last_status_code", "last_result", "updated_at"])
    record_audit(actor, "api_test.executed", "api_testing.APITestCase", case.pk,
                 f"{case.name}: ok={result['ok']} status={result['status_code']} "
                 f"kind={result['error_kind']} ms={result['latency_ms']}", request=request)
    return result


def run_test_cases(actor, cases, concurrency=1, request=None, transport=None):
    cases = list(cases)
    concurrency = max(1, min(int(concurrency or 1), 10))
    if concurrency == 1 or len(cases) <= 1:
        return [run_test_case(actor, case, request=request, transport=transport) for case in cases]
    from django.db import close_old_connections, connection

    def _run(case):
        try:
            return run_test_case(actor, case, request=request, transport=transport)
        finally:
            close_old_connections()
            connection.close()

    results = [None] * len(cases)
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = {pool.submit(_run, case): i for i, case in enumerate(cases)}
        for future in as_completed(futures):
            results[futures[future]] = future.result()
    return results
