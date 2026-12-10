"""Employee Test Console service.

For each selected employee: log in to Odoo with THAT employee's own
id+password (matched server-side by Odoo — we record whether Odoo accepted
it and who Odoo says the employee is), then run the chosen action
(expense/leave/permission/onduty apply) and persist a complete per-employee
log row: sent time, response time, latencies, HTTP status, created Odoo
record id + state, request/response excerpt (redacted), error kind/message.

Status refresh re-logins per employee and reads their Odoo lists back, so
HR approve/reject decisions made in Odoo show up here (odoo_state +
status_checked_at). Threaded (10 workers) so 130 employees take ~1 minute,
not sequential ages; run detail page polls the DB every 2s.
"""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date

import httpx
from django.db import close_old_connections, connection
from django.utils import timezone

from modules.api_testing.services.runner import redact
from modules.odoo_connections.models import OdooConnection
from modules.odoo_connections.services.adapters import AdapterError, AuthSession, get_adapter
from modules.odoo_connections.services.credentials import decrypt_credential, encrypt_credential
from modules.test_execution.models import EmployeeActionResult, EmployeeActionRun

WORKERS = 10
_TIMEOUT = 20.0

ACTION_PATHS = {
    "login": None,
    "expense": ("POST", "/api/v1/hrms/expenses/apply"),
    "leave": ("POST", "/api/v1/hrms/leaves/apply"),
    "permission": ("POST", "/api/v1/hrms/permissions/apply"),
    "onduty": ("POST", "/api/v1/hrms/onduty/apply"),
    # Manufacturing reads via Odoo web dataset → standardized {status: ok, records: [...]}
}

MRP_READ_ACTIONS = {
    "manufacturing_mo": {
        "model": "mrp.production", "fields": ["id", "name", "state", "product_id", "product_qty"],
        "domain": [["state", "in", ["draft", "confirmed", "progress", "to_close"]]],
        "label": "/web/dataset/call_kw/mrp.production/search_read",
    },
    "manufacturing_wo": {
        "model": "mrp.workorder", "fields": ["id", "name", "state", "production_id"],
        "domain": [["state", "not in", ["done", "cancel"]]],
        "label": "/web/dataset/call_kw/mrp.workorder/search_read",
    },
    "manufacturing_bom": {
        "model": "mrp.bom", "fields": ["id", "product_tmpl_id", "product_qty"],
        "domain": [],
        "label": "/web/dataset/call_kw/mrp.bom/search_read",
    },
    "manufacturing_stock": {
        "model": "stock.quant", "fields": ["id", "product_id", "quantity", "location_id"],
        "domain": [["quantity", ">", 0]],
        "label": "/web/dataset/call_kw/stock.quant/search_read",
    },
}
LIST_PATHS = {
    "expense": ("/api/v1/hrms/expenses", "expenses"),
    "leave": ("/api/v1/hrms/leaves", "leaves"),
    "permission": ("/api/v1/hrms/permissions", "permissions"),
    "onduty": ("/api/v1/hrms/onduty", "onduty"),
}


def _default_connection(environment):
    return (OdooConnection.objects.filter(environment=environment, is_active=True, is_deleted=False)
            .filter(is_default=True).first()
            or OdooConnection.objects.filter(environment=environment, is_active=True, is_deleted=False).first())


def _adapter_for(environment, auth_type, transport=None):
    connection_obj = _default_connection(environment)
    config = {}
    if connection_obj is not None and connection_obj.auth_config_id:
        cfg = connection_obj.auth_config
        config.update(cfg.config or {})
        if cfg.login_endpoint:
            config["login_endpoint"] = cfg.login_endpoint
        if cfg.me_endpoint:
            config["me_endpoint"] = cfg.me_endpoint
    base_url = connection_obj.effective_base_url if connection_obj else environment.base_url
    return get_adapter(auth_type, base_url.rstrip("/"), config=config,
                       timeout=_TIMEOUT, verify_tls=True, transport=transport)


def _client_for(adapter, session):
    client = httpx.Client(base_url=adapter.base_url, timeout=_TIMEOUT,
                          verify=adapter.verify_tls, follow_redirects=True,
                          transport=adapter.transport)
    for name, value in (session.cookies or {}).items():
        client.cookies.set(name, value)
    return client


def _session_fields(session):
    """Field values to store for a fresh login (applied by the main thread —
    worker threads must not write shared model instances)."""
    blob = session.token or json.dumps(session.cookies or {})
    ciphertext, _fingerprint = encrypt_credential(blob)
    expires_at = None
    if session.expires_at:
        try:
            from datetime import datetime, timezone as dt_tz

            expires_at = datetime.fromisoformat(str(session.expires_at).replace("Z", "+00:00"))
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=dt_tz.utc)
        except ValueError:
            expires_at = None
    return {
        "session_token_encrypted": ciphertext,
        "session_status": "logged_in",
        "session_started_at": timezone.now(),
        "session_expires_at": expires_at,
    }


def _cleared_session_fields():
    return {
        "session_token_encrypted": "",
        "session_status": "logged_out",
        "session_started_at": None,
        "session_expires_at": None,
    }


def _session_expired(user):
    return bool(user.session_expires_at and user.session_expires_at <= timezone.now())


def _load_stored_session(user, auth_type, base_url):
    if not user.session_token_encrypted:
        return None
    blob = decrypt_credential(user.session_token_encrypted)
    identifier = user.username or user.employee_code
    if auth_type == "web_session":
        try:
            cookies = json.loads(blob) if blob else {}
        except ValueError:
            cookies = {}
        return AuthSession(auth_type=auth_type, base_url=base_url, identifier=identifier, cookies=cookies)
    return AuthSession(auth_type=auth_type, base_url=base_url, identifier=identifier, token=blob)


def _excerpt(resp):
    try:
        return json.dumps(redact(resp.json()), default=str)[:1200]
    except ValueError:
        return (resp.text or "")[:1200]


def _process_user(run, user, transport=None):
    """Login one employee (own credentials) + optional action. Always returns a result dict."""
    environment = run.environment
    auth_type = user.auth_type or environment.default_auth_type or "employee_token"
    # Manufacturing actions always use web-session login with the employee's own credentials.
    if run.action.startswith("manufacturing_"):
        auth_type = "web_session"
    identifier = (user.username or user.employee_code) if auth_type == "web_session" else user.employee_code
    if auth_type == "web_session" and user.username:
        identifier = user.username
    password = decrypt_credential(user.credential_encrypted)
    params = run.parameters or {}
    result = {
        "run": run, "test_user": user, "employee_code": user.employee_code,
        "odoo_employee_name": "", "login_ok": False, "login_latency_ms": None,
        "action_ok": False, "http_status": None, "latency_ms": None, "action_latency_ms": None,
        "odoo_record_id": "", "odoo_state": "", "error_kind": "", "error_message": "",
        "request_sent_at": timezone.now(), "response_at": None, "details": {},
    }
    adapter = _adapter_for(environment, auth_type, transport=transport)
    started = time.perf_counter()

    # --- Logout action: close the stored Odoo session (best-effort server call) ---
    if run.action == "logout":
        if user.session_status != "logged_in" or not user.session_token_encrypted:
            result["action_ok"] = True
            result["http_status"] = 200
            result["error_kind"] = "ok"
            result["details"] = {"already_logged_out": True}
            result["latency_ms"] = 0.0
            result["response_at"] = timezone.now()
            return result
        stored = _load_stored_session(user, auth_type, adapter.base_url)
        try:
            adapter.logout(stored)
        except Exception:
            pass
        result["_session_update"] = _cleared_session_fields()
        result["action_ok"] = True
        result["http_status"] = 200
        result["error_kind"] = "ok"
        result["details"] = {"was_logged_in": True, "logged_out_now": True}
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        result["action_latency_ms"] = result["latency_ms"]
        result["response_at"] = timezone.now()
        return result

    session = None
    if run.action == "login":
        try:
            session = adapter.authenticate({"identifier": identifier, "password": password})
        except AdapterError as exc:
            result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
            result["login_latency_ms"] = result["latency_ms"]
            result["response_at"] = timezone.now()
            result["error_kind"] = exc.error_kind
            result["error_message"] = f"Login failed for {identifier}: {exc.message}"[:1000]
            result["details"] = {"login_identifier": identifier, "matched_in_odoo": False}
            return result
        result["login_latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        result["login_ok"] = True
        result["odoo_employee_name"] = session.employee_name or ""
        result["details"]["login_identifier"] = identifier
        result["details"]["matched_in_odoo"] = True
        result["details"]["odoo_employee_name"] = result["odoo_employee_name"]
        try:
            me_ok, _msg = adapter.authenticated_check(session)
            result["details"]["me_check_ok"] = bool(me_ok)
        except Exception:
            result["details"]["me_check_ok"] = False
        result["_session_update"] = _session_fields(session)
        result["details"]["session_stored"] = True
        result["action_ok"] = True
        result["http_status"] = 200
        result["action_latency_ms"] = 0.0
        result["latency_ms"] = result["login_latency_ms"]
        result["response_at"] = timezone.now()
        result["details"]["server_responded_at"] = result["response_at"].isoformat()
        return result

    # --- Manufacturing reads: fresh login each time with own credentials (web session) ---
    if run.action in MRP_READ_ACTIONS:
        spec = MRP_READ_ACTIONS[run.action]
        try:
            session = adapter.authenticate({"identifier": identifier, "password": password})
        except AdapterError as exc:
            result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
            result["login_latency_ms"] = result["latency_ms"]
            result["response_at"] = timezone.now()
            result["error_kind"] = exc.error_kind
            result["error_message"] = f"Login failed for {identifier}: {exc.message}"[:1000]
            result["details"] = {"login_identifier": identifier, "matched_in_odoo": False}
            return result
        result["login_latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        result["login_ok"] = True
        result["details"]["login_identifier"] = identifier
        result["details"]["matched_in_odoo"] = True
        result["details"]["auth_mode"] = "fresh_login"
        action_started = time.perf_counter()
        result["request_sent_at"] = timezone.now()
        try:
            with _client_for(adapter, session) as client:
                body = {"model": spec["model"], "method": "search_read",
                        "args": [spec["domain"]],
                        "kwargs": {"fields": spec["fields"], "limit": int(params.get("limit") or 20)}}
                result["details"]["request"] = {"method": "POST", "path": spec["label"], "body": redact(body)}
                resp = client.post(spec["label"], json=body, timeout=_TIMEOUT)
        except httpx.TimeoutException as exc:
            result.update({"error_kind": "timeout", "error_message": f"Timeout: {exc}"[:1000]})
            result["action_latency_ms"] = round((time.perf_counter() - action_started) * 1000, 1)
            result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
            result["response_at"] = timezone.now()
            return result
        except httpx.HTTPError as exc:
            result.update({"error_kind": "connect", "error_message": f"{type(exc).__name__}: {exc}"[:1000]})
            result["action_latency_ms"] = round((time.perf_counter() - action_started) * 1000, 1)
            result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
            result["response_at"] = timezone.now()
            return result
        result["response_at"] = timezone.now()
        result["http_status"] = resp.status_code
        result["action_latency_ms"] = round((time.perf_counter() - action_started) * 1000, 1)
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        result["details"]["response"] = _excerpt(resp)
        result["details"]["server_responded_at"] = result["response_at"].isoformat()
        try:
            payload = resp.json()
        except ValueError:
            payload = {}
        records = []
        if isinstance(payload, dict):
            records = payload.get("result") or payload.get("records") or []
        result["details"]["records_count"] = len(records) if isinstance(records, list) else 0
        result["details"]["records_sample"] = records[:5] if isinstance(records, list) else []
        if resp.status_code == 200 and (not isinstance(payload, dict) or payload.get("status") != "error"):
            result["action_ok"] = True
            result["odoo_record_id"] = f"{spec['model']} x{len(records) if isinstance(records, list) else 0}"
            result["odoo_state"] = f"{len(records) if isinstance(records, list) else 0} records"
            result["error_kind"] = "ok"
        else:
            result["error_kind"] = "auth" if resp.status_code in (401, 403) else (
                "http_5xx" if resp.status_code >= 500 else "business")
            result["error_message"] = str(payload.get("message") if isinstance(payload, dict) else "")[:1000] \
                or f"HTTP {resp.status_code}"
        return result

    # --- Apply actions (expense/leave/permission/onduty): login-gated ---
    if user.session_status != "logged_in" or not user.session_token_encrypted or _session_expired(user):
        if _session_expired(user):
            result["_session_update"] = _cleared_session_fields()
        result["latency_ms"] = 0.0
        result["response_at"] = timezone.now()
        result["error_kind"] = "not_logged_in"
        result["error_message"] = "This employee is not logged in yet — first click Login Test for this employee."
        result["details"] = {"auth_mode": "existing_session_required", "was_logged_in": False}
        return result
    session = _load_stored_session(user, auth_type, adapter.base_url)
    result["login_ok"] = True
    result["login_latency_ms"] = 0.0
    result["details"]["auth_mode"] = "existing_session"
    result["details"]["session_started_at"] = user.session_started_at.isoformat() if user.session_started_at else None

    method, path = ACTION_PATHS[run.action]
    today = date.today().isoformat()
    reason = (params.get("reason") or "").strip()
    action_started = time.perf_counter()
    result["request_sent_at"] = timezone.now()
    try:
        with _client_for(adapter, session) as client:
            headers = session.auth_headers()
            if run.action == "expense":
                category_id = params.get("category_id")
                if not category_id:
                    cat_resp = client.get("/api/v1/hrms/expense-categories", headers=headers, timeout=_TIMEOUT)
                    cats = (cat_resp.json().get("categories") or []) if cat_resp.status_code == 200 else []
                    category_id = cats[0]["id"] if cats else None
                    result["details"]["fetched_category_id"] = category_id
                body = {"description": reason, "date": params.get("date") or today,
                        "category_id": category_id, "amount": float(params.get("amount") or 100)}
            elif run.action == "leave":
                leave_type_id = params.get("leave_type_id")
                if not leave_type_id:
                    lt_resp = client.get("/api/v1/hrms/leaves/types", headers=headers, timeout=_TIMEOUT)
                    types = (lt_resp.json().get("leave_types") or []) if lt_resp.status_code == 200 else []
                    leave_type_id = types[0]["id"] if types else None
                    result["details"]["fetched_leave_type_id"] = leave_type_id
                    result["details"]["leave_types_status"] = lt_resp.status_code
                if not leave_type_id:
                    # Fallback: leave-types endpoint may be undeployed (404 on odoo.sh) —
                    # first type from the existing balance endpoint.
                    bal_resp = client.get("/api/v1/hrms/leaves/balance", headers=headers, timeout=_TIMEOUT)
                    balances = (bal_resp.json().get("balances") or []) if bal_resp.status_code == 200 else []
                    leave_type_id = balances[0]["leave_type_id"] if balances else None
                    result["details"]["fallback_leave_type_id"] = leave_type_id
                    result["details"]["balance_status"] = bal_resp.status_code
                body = {"leave_type_id": leave_type_id,
                        "date_from": params.get("date_from") or today,
                        "date_to": params.get("date_to") or today, "reason": reason}
            elif run.action == "permission":
                body = {"date": params.get("date") or today,
                        "start_time": float(params.get("start_time") or 10.5),
                        "expected_return": float(params.get("expected_return") or 15.5),
                        "reason": reason}
            else:  # onduty
                body = {"date": params.get("date") or today,
                        "destination": (params.get("destination") or "Client Site"),
                        "purpose": reason}
            result["details"]["request"] = {"method": method, "path": path, "body": redact(body)}
            resp = client.request(method, path, json=body, headers=headers, timeout=_TIMEOUT)
    except httpx.TimeoutException as exc:
        result.update({"error_kind": "timeout", "error_message": f"Timeout: {exc}"[:1000]})
        result["action_latency_ms"] = round((time.perf_counter() - action_started) * 1000, 1)
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        result["response_at"] = timezone.now()
        return result
    except httpx.HTTPError as exc:
        result.update({"error_kind": "connect", "error_message": f"{type(exc).__name__}: {exc}"[:1000]})
        result["action_latency_ms"] = round((time.perf_counter() - action_started) * 1000, 1)
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        result["response_at"] = timezone.now()
        return result

    result["response_at"] = timezone.now()
    result["http_status"] = resp.status_code
    result["action_latency_ms"] = round((time.perf_counter() - action_started) * 1000, 1)
    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
    try:
        payload = resp.json()
    except ValueError:
        payload = {}
    result["details"]["response"] = _excerpt(resp)
    result["details"]["server_responded_at"] = result["response_at"].isoformat()
    if isinstance(payload, dict):
        result["odoo_employee_name"] = str((payload.get("employee") or {}).get("name") or result["odoo_employee_name"])
    if resp.status_code == 200 and (not isinstance(payload, dict) or payload.get("status") != "error"):
        result["action_ok"] = True
        result["odoo_record_id"] = str(payload.get("id") or "")
        result["odoo_state"] = str(payload.get("state") or "")
        result["error_kind"] = "ok"
    else:
        result["error_kind"] = "auth" if resp.status_code in (401, 403) else (
            "http_5xx" if resp.status_code >= 500 else "business")
        result["error_message"] = str(payload.get("message") if isinstance(payload, dict) else "")[:1000] \
            or f"HTTP {resp.status_code}"
        if resp.status_code in (401, 403):
            # Stored session rejected/expired by Odoo — main thread clears it so UI state is truthful.
            result["_session_update"] = _cleared_session_fields()
            result["details"]["session_expired_cleared"] = True
    return result


def _persist_result(result_kwargs):
    return EmployeeActionResult.objects.create(**result_kwargs)


def execute_run(run_id, transport=None, workers=WORKERS):
    """Run all selected employees for a console run (sync; thread wrapper below)."""
    run = EmployeeActionRun.objects.select_related("environment").get(pk=run_id)
    users = list(run._selected_users) if hasattr(run, "_selected_users") else []
    if not users:
        # Fallback (e.g. after restart): use stored codes in parameters
        from modules.test_users.models import TestUser

        codes = (run.parameters or {}).get("employee_codes") or []
        users = list(TestUser.objects.filter(environment=run.environment, employee_code__in=codes,
                                             is_deleted=False).order_by("employee_code"))
    run.total_count = len(users)
    run.save(update_fields=["total_count", "updated_at"])

    def _work(user):
        try:
            return _process_user(run, user, transport=transport)
        finally:
            close_old_connections()
            connection.close()

    done = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_work, user): user for user in users}
        for future in as_completed(futures):
            try:
                kwargs = future.result()
            except Exception as exc:  # never lose an employee row silently
                user = futures[future]
                kwargs = {
                    "run": run, "test_user": user, "employee_code": user.employee_code,
                    "login_ok": False, "action_ok": False, "error_kind": "connect",
                    "error_message": f"Worker error: {type(exc).__name__}: {exc}"[:1000],
                    "request_sent_at": timezone.now(), "response_at": timezone.now(), "details": {},
                }
            session_update = kwargs.pop("_session_update", None)
            _persist_result({k: v for k, v in kwargs.items()})
            if session_update and kwargs.get("test_user") is not None:
                from modules.test_users.models import TestUser

                TestUser.objects.filter(pk=kwargs["test_user"].pk).update(
                    updated_at=timezone.now(), **session_update)
            done += 1
            if done % 10 == 0 or done == len(users):
                run.refresh_from_db()
                run.success_count = run.results.filter(action_ok=True).count()
                run.login_success_count = run.results.filter(login_ok=True).count()
                run.failure_count = done - run.success_count
                run.save(update_fields=["success_count", "failure_count", "login_success_count", "updated_at"])
    run.refresh_from_db()
    run.success_count = run.results.filter(action_ok=True).count()
    run.login_success_count = run.results.filter(login_ok=True).count()
    run.failure_count = run.total_count - run.success_count
    run.status = "completed"
    run.finished_at = timezone.now()
    run.save(update_fields=["success_count", "failure_count", "login_success_count",
                            "status", "finished_at", "updated_at"])
    return run


def launch_run(run_id):
    thread = threading.Thread(target=execute_run, args=(run_id,), daemon=True,
                              name=f"console-run-{str(run_id)[:8]}")
    thread.start()
    return thread


def refresh_run_statuses(run, transport=None, workers=WORKERS):
    """Re-login per employee and read their Odoo lists back; update odoo_state
    so HR approve/reject done in Odoo appears here."""
    from modules.test_users.models import TestUser

    list_path, list_key = LIST_PATHS.get(run.action, (None, None))
    if not list_path:
        return 0
    run.refresh_started_at = timezone.now()
    run.refresh_finished_at = None
    run.save(update_fields=["refresh_started_at", "refresh_finished_at", "updated_at"])
    results = list(run.results.exclude(odoo_record_id=""))
    targets = [r for r in results if r.odoo_record_id]
    by_code = {u.employee_code: u for u in TestUser.objects.filter(
        pk__in=[r.test_user_id for r in targets if r.test_user_id])}
    environment = run.environment  # populate FK cache in main thread; workers must not lazy-load shared instance

    def _work(result):
        try:
            user = by_code.get(result.employee_code)
            if user is None:
                return None
            auth_type = user.auth_type or environment.default_auth_type or "employee_token"
            adapter = _adapter_for(environment, auth_type, transport=transport)
            if user.session_status != "logged_in" or not user.session_token_encrypted or _session_expired(user):
                return None  # no active session — status refresh needs a fresh Login Test first
            session = _load_stored_session(user, auth_type, adapter.base_url)
            if session is None:
                return None
            with _client_for(adapter, session) as client:
                resp = client.get(list_path, headers=session.auth_headers(), timeout=_TIMEOUT)
            if resp.status_code != 200:
                return None
            items = resp.json().get(list_key) or []
            for item in items:
                if str(item.get("id")) == str(result.odoo_record_id):
                    return result, str(item.get("state") or "")
            return result, "__not_found__"
        finally:
            close_old_connections()
            connection.close()

    updated = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_work, r): r for r in targets}
        for future in as_completed(futures):
            outcome = future.result()
            if not outcome:
                continue
            result, state = outcome
            result.odoo_state = state
            result.status_checked_at = timezone.now()
            result.details = {**(result.details or {}), "status_refresh": "checked"}
            result.save(update_fields=["odoo_state", "status_checked_at", "details", "updated_at"])
            updated += 1
    run.refresh_finished_at = timezone.now()
    run.save(update_fields=["refresh_finished_at", "updated_at"])
    return updated


def launch_refresh(run_id):
    def _target():
        run = EmployeeActionRun.objects.get(pk=run_id)
        refresh_run_statuses(run)

    thread = threading.Thread(target=_target, daemon=True, name=f"console-refresh-{str(run_id)[:8]}")
    thread.start()
    return thread
