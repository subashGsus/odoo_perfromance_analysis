"""Locust runtime locustfile (Stage 5) — STANDALONE, no Django imports.

Reads a run manifest JSON (path in env LOCUST_RUN_MANIFEST) written by the
platform supervisor. Writes one JSONL event per HTTP attempt to
env LOCUST_EVENTS_FILE. Credentials live only in the manifest file
(supervisor deletes it after the run) — never in argv/logs.

Identity rule (hard): each VU instance leases ONE distinct identity from the
manifest in on_start, logs in ONCE with it (own token/cookies in-memory),
runs workflow steps with {{placeholders}} substituted from that identity,
and logs out best-effort in on_stop. Login failures skip the workflow.
"""
import itertools
import json
import os
import random
import re
import threading
import time
from datetime import date, datetime, timezone

import requests
from locust import HttpUser, task

MANIFEST_PATH = os.environ.get("LOCUST_RUN_MANIFEST", "")
EVENTS_PATH = os.environ.get("LOCUST_EVENTS_FILE", "")
SUMMARY_PATH = os.environ.get("LOCUST_SUMMARY_FILE", "")

with open(MANIFEST_PATH, encoding="utf-8") as fh:
    MANIFEST = json.load(fh)

BASE_URL = MANIFEST["base_url"].rstrip("/")
TIMEOUT = float(MANIFEST.get("timeout_seconds") or 10)
THINK_MIN = float(MANIFEST.get("think_min") or 1.0)
THINK_MAX = float(MANIFEST.get("think_max") or 3.0)
USERS = MANIFEST.get("users") or []
STEPS = [s for s in MANIFEST.get("steps", []) if s.get("enabled", True)]
AUTH = MANIFEST.get("auth") or {}
EXECUTION_TYPE = MANIFEST.get("execution_type") or "sequential"
USER_CLASS = MANIFEST.get("user_class") or "hrms_employee"

_lock = threading.Lock()
_identity_counter = itertools.count()
_event_buffer = []
_EVENTS_FILE = open(EVENTS_PATH, "a", encoding="utf-8") if EVENTS_PATH else None


def _log_event(event):
    event.setdefault("ts", datetime.now(timezone.utc).isoformat())
    line = json.dumps(event, default=str)
    with _lock:
        _event_buffer.append(line)
        if len(_event_buffer) >= 25 and _EVENTS_FILE:
            _EVENTS_FILE.write("\n".join(_event_buffer) + "\n")
            _EVENTS_FILE.flush()
            _event_buffer.clear()


def _flush_events():
    with _lock:
        if _EVENTS_FILE and _event_buffer:
            _EVENTS_FILE.write("\n".join(_event_buffer) + "\n")
            _EVENTS_FILE.flush()
            _event_buffer.clear()


PLACEHOLDER_KEYS = ("employee_code", "username", "password", "date", "month", "year",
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


def _error_kind(status, validation_ok):
    if validation_ok:
        return "ok"
    if status in (401, 403):
        return "auth"
    if status and status >= 500:
        return "http_5xx"
    if status and status >= 400:
        return "http_4xx"
    return "business"


def _is_login_step(step):
    name = (step.get("name") or "").lower()
    path = (step.get("path") or "").lower()
    return "login" in name or path.rstrip("/").endswith("/auth/login") or path == "/web/login"


def _is_logout_step(step):
    name = (step.get("name") or "").lower()
    path = (step.get("path") or "").lower()
    return "logout" in name or "logout" in path


class _BaseUser(HttpUser):
    abstract = True
    host = BASE_URL

    def wait_time(self):
        return random.uniform(THINK_MIN, THINK_MAX)

    # -- identity ----------------------------------------------------------
    def _lease_identity(self):
        index = next(_identity_counter)
        if not USERS:
            return {"employee_code": "", "password": "", "role": ""}
        return USERS[index % len(USERS)]

    def _context(self):
        today = date.today()
        return {
            "employee_code": self._identity.get("employee_code", ""),
            "username": self._identity.get("username") or self._identity.get("employee_code", ""),
            "password": self._identity.get("password", ""),
            "date": getattr(self, "_run_date", None) or today.isoformat(),
            "month": today.month, "year": today.year,
            "leave_type_id": getattr(self, "_leave_type_id", None),
            "expense_category_id": getattr(self, "_expense_category_id", None),
        }

    # -- event-logged request ------------------------------------------------
    def _do_request(self, step_name, method, path_template, payload=None, query=None,
                    expected=200, module="", form_data=None, _retried=False, is_login=False):
        context = self._context()
        path = substitute(path_template, context)
        body = substitute(payload, context) if payload is not None else None
        params = substitute(query, context) if query else None
        started = time.perf_counter()
        status, resp, exc_kind = None, None, None
        try:
            if form_data is not None:
                resp = self.client.request(method, path, data=form_data, timeout=TIMEOUT)
            elif method in ("POST", "PATCH", "PUT"):
                resp = self.client.request(method, path, json=body if body is not None else {},
                                           params=params, timeout=TIMEOUT)
            else:
                resp = self.client.request(method, path, params=params, timeout=TIMEOUT)
            status = resp.status_code if resp is not None else 0
            if status == 0:
                exc_kind = "connect"
        except (requests.exceptions.Timeout, TimeoutError):
            exc_kind = "timeout"
        except (requests.exceptions.ConnectionError, requests.exceptions.ConnectTimeout):
            exc_kind = "connect"
        except Exception:
            exc_kind = "connect"
        latency_ms = round((time.perf_counter() - started) * 1000, 1)

        if exc_kind and not _retried and not is_login:
            # retry-once on connection-level errors only (documented policy)
            return self._do_request(step_name, method, path_template, payload, query,
                                    expected, module, form_data, _retried=True, is_login=is_login)

        ok = bool(resp is not None and status != 0 and status == expected)
        kind = exc_kind or _error_kind(status, ok)
        _log_event({
            "kind": "http", "step": step_name,
            "user_code": self._identity.get("employee_code", ""),
            "user_role": self._identity.get("role", ""),
            "method": method.upper(), "path_label": path_template, "module": module,
            "status": status if status else None, "latency_ms": latency_ms,
            "ok": ok, "error_kind": kind,
        })
        return resp

    def _run_step(self, step):
        resp = self._do_request(
            step.get("name") or f"step_{step.get('order')}", step.get("method", "GET"),
            step.get("path") or step.get("custom_path") or "/",
            payload=step.get("payload_template") or step.get("payload") or {},
            query=step.get("query_params") or step.get("query") or {},
            expected=int(step.get("expected_status") or 200),
            module=step.get("module") or "")
        wait_after = float(step.get("wait_seconds_after") or 0)
        if wait_after > 0:
            time.sleep(wait_after)
        return resp

    def _fetch_context_ids(self):
        blob = json.dumps(STEPS)
        if "{{leave_type_id}}" in blob and getattr(self, "_leave_type_id", None) is None:
            resp = self._do_request("context_leave_types", "GET", "/api/v1/hrms/leaves/types", expected=200, module="Leave")
            leave_id = None
            if resp is not None and resp.status_code == 200:
                try:
                    items = resp.json().get("leave_types") or []
                    leave_id = items[0]["id"] if items else None
                except Exception:
                    leave_id = None
            if leave_id is None:
                resp = self._do_request("context_leave_balance", "GET", "/api/v1/hrms/leaves/balance", expected=200, module="Leave")
                if resp is not None and resp.status_code == 200:
                    try:
                        balances = resp.json().get("balances") or []
                        leave_id = balances[0]["leave_type_id"] if balances else None
                    except Exception:
                        leave_id = None
            self._leave_type_id = leave_id
        if "{{expense_category_id}}" in blob and getattr(self, "_expense_category_id", None) is None:
            resp = self._do_request("context_expense_categories", "GET", "/api/v1/hrms/expense-categories", expected=200, module="Expense")
            if resp is not None and resp.status_code == 200:
                try:
                    items = resp.json().get("categories") or []
                    self._expense_category_id = items[0]["id"] if items else None
                except Exception:
                    self._expense_category_id = None


class HRMSEmployeeUser(_BaseUser):
    """HRMS employee: per-user Bearer token (login once in on_start)."""

    def on_start(self):
        self._identity = self._lease_identity()
        self._run_date = date.today().isoformat()
        self._leave_type_id = None
        self._expense_category_id = None
        self._auth_failed = False
        login_path = AUTH.get("login_path") or "/api/v1/hrms/auth/login"
        login_payload = AUTH.get("login_payload") or {
            "employee_code": "{{employee_code}}", "password": "{{password}}"}
        resp = self._do_request("login", "POST", login_path, payload=login_payload,
                                expected=200, module="Auth", is_login=True)
        token = None
        if resp is not None and resp.status_code == 200:
            try:
                token = resp.json().get("token")
            except Exception:
                token = None
            if token:
                self.client.headers.update({"Authorization": f"Bearer {token}"})
        if not token:
            self._auth_failed = True
            return
        self._fetch_context_ids()

    def on_stop(self):
        if getattr(self, "_auth_failed", True):
            return
        logout_path = AUTH.get("logout_path") or "/api/v1/hrms/auth/logout"
        try:
            self._do_request("logout", "POST", logout_path, payload={}, expected=200, module="Auth")
        except Exception:
            pass
        finally:
            _flush_events()


class ManufacturingUser(_BaseUser):
    """Manufacturing user: real Odoo web session (cookies live on this VU's client)."""

    def _web_login(self):
        login_path = AUTH.get("login_path") or "/web/login"
        started = time.perf_counter()
        status, kind = None, "connect"
        try:
            page = self.client.get(login_path, timeout=TIMEOUT)
            status = page.status_code
            csrf_match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page.text or "")
            if not csrf_match:
                csrf_match = re.search(r'value="([^"]+)"[^>]*name="csrf_token"', page.text or "")
            csrf = csrf_match.group(1) if csrf_match else ""
            data = {"login": self._identity.get("username") or self._identity.get("employee_code", ""),
                    "password": self._identity.get("password", ""), "csrf_token": csrf,
                    "redirect": "/web"}
            resp = self.client.post(login_path, data=data, timeout=TIMEOUT)
            status = resp.status_code
            final_path = resp.url.path if getattr(resp, "url", None) else ""
            cookies = self.client.cookies.get_dict() if hasattr(self.client.cookies, "get_dict") else {}
            ok = bool(cookies.get("session_id")) and final_path != "/web/login"
            kind = "ok" if ok else "auth"
            _log_event({"kind": "http", "step": "login", "user_code": self._identity.get("employee_code", ""),
                        "user_role": self._identity.get("role", ""), "method": "POST",
                        "path_label": login_path, "module": "Auth", "status": status,
                        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
                        "ok": ok, "error_kind": kind})
            return ok
        except Exception:
            _log_event({"kind": "http", "step": "login", "user_code": self._identity.get("employee_code", ""),
                        "user_role": self._identity.get("role", ""), "method": "POST",
                        "path_label": login_path, "module": "Auth", "status": status,
                        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
                        "ok": False, "error_kind": kind})
            return False

    def on_start(self):
        self._identity = self._lease_identity()
        self._run_date = date.today().isoformat()
        self._leave_type_id = None
        self._expense_category_id = None
        self._auth_failed = not self._web_login()

    def on_stop(self):
        if getattr(self, "_auth_failed", True):
            return
        try:
            self._do_request("logout", "GET", AUTH.get("logout_path") or "/web/session/logout",
                             expected=200, module="Auth")
        except Exception:
            pass
        finally:
            _flush_events()


_BaseActiveClass = ManufacturingUser if USER_CLASS == "manufacturing" else HRMSEmployeeUser

# Locust collects every non-abstract HttpUser subclass in the module and reads
# tasks from the class namespace at creation time (post-hoc setattr is NOT
# collected). So: remove the inactive class name, then build the concrete
# user class with type() so the metaclass sees the dynamic task methods.
if USER_CLASS == "manufacturing":
    globals().pop("HRMSEmployeeUser", None)
else:
    globals().pop("ManufacturingUser", None)

_workflow_steps = [s for s in STEPS if not _is_login_step(s) and not _is_logout_step(s)]


def _run_sequence(self):
    if getattr(self, "_auth_failed", False):
        return
    for step in _workflow_steps:
        self._run_step(step)


def _make_weighted(step):
    def _weighted(self):
        if getattr(self, "_auth_failed", False):
            return
        self._run_step(step)

    _weighted.__name__ = f"step_{step.get('order')}"
    return _weighted


_namespace = {"abstract": False}
if EXECUTION_TYPE == "sequential":
    _namespace["run_sequence"] = task(1)(_run_sequence)
else:
    for _index, _step in enumerate(_workflow_steps):
        _namespace[f"step_{_index}"] = task(int(_step.get("weight") or 1))(_make_weighted(_step))

ActiveUserClass = type(_BaseActiveClass.__name__, (_BaseActiveClass,), _namespace)

# Bind the concrete class under its canonical name (replacing the base class
# definition, which Locust would otherwise also collect) and drop the aliases.
globals()[_BaseActiveClass.__name__] = ActiveUserClass
globals().pop("ActiveUserClass", None)
globals().pop("_BaseActiveClass", None)


from locust import events  # noqa: E402


@events.quitting.add_listener
def _save_summary(environment, **kwargs):
    _flush_events()
    if SUMMARY_PATH:
        try:
            stats = environment.stats
            payload = {
                "total_requests": stats.total.num_requests,
                "total_failures": stats.total.num_failures,
                "users_at_quit": environment.user_count if hasattr(environment, "user_count") else None,
                "manifest_users": len(USERS),
            }
            with open(SUMMARY_PATH, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
        except Exception:
            pass
    if _EVENTS_FILE:
        _EVENTS_FILE.flush()
