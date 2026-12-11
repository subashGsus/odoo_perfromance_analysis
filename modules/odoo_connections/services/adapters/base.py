"""Adapter base: error taxonomy + shared httpx plumbing.

Adapters are the ONLY code that knows each Odoo auth mechanism's quirks.
They normalize every outcome to AdapterError.error_kind in:
  timeout | connect | auth | http_4xx | http_5xx | parse | business | config_missing
which the connection-test probes and (Stage 5) runner metrics report distinctly.
"""
from dataclasses import dataclass, field

import httpx


class AdapterError(Exception):
    def __init__(self, message, error_kind="business"):
        super().__init__(message)
        self.message = message
        self.error_kind = error_kind


def classify_exception(exc):
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.NetworkError)):
        return "connect"
    return "connect"


@dataclass
class AuthSession:
    auth_type: str
    base_url: str
    identifier: str = ""
    token: str = ""
    cookies: dict = field(default_factory=dict)
    expires_at: str = ""
    employee_name: str = ""

    def auth_headers(self):
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}


class BaseOdooAdapter:
    auth_type = "base"
    default_login_endpoint = ""
    default_me_endpoint = ""

    def __init__(self, base_url, config=None, timeout=10.0, verify_tls=True, transport=None):
        self.base_url = base_url.rstrip("/")
        self.config = config or {}
        self.timeout = float(timeout)
        self.verify_tls = verify_tls
        self.transport = transport

    def endpoint(self, key, default):
        return self.config.get(key) or default

    def _client(self):
        return httpx.Client(
            base_url=self.base_url,
            timeout=httpx.Timeout(self.timeout, connect=min(5.0, self.timeout)),
            verify=self.verify_tls,
            follow_redirects=True,
            transport=self.transport,
        )

    # -- probes ------------------------------------------------------------
    def check_reachable(self):
        """(ok, error_kind, message) — any HTTP response means reachable."""
        try:
            with self._client() as client:
                resp = client.get("/")
            return True, "ok", f"HTTP {resp.status_code} from {self.base_url}"
        except httpx.HTTPError as exc:
            kind = classify_exception(exc)
            return False, kind, f"{type(exc).__name__}: {exc}"

    def check_login_endpoint(self):
        login = self.endpoint("login_endpoint", self.default_login_endpoint)
        if not login:
            return False, "config_missing", "No login endpoint configured."
        try:
            with self._client() as client:
                resp = client.get(login)
            if resp.status_code == 404:
                return False, "http_4xx", f"Login endpoint {login} returned 404."
            return True, "ok", f"Login endpoint {login} responded HTTP {resp.status_code}."
        except httpx.HTTPError as exc:
            kind = classify_exception(exc)
            return False, kind, f"{type(exc).__name__}: {exc}"

    # -- auth (per-adapter) --------------------------------------------------
    def authenticate(self, identity):
        raise NotImplementedError

    def authenticated_check(self, session):
        raise NotImplementedError

    def logout(self, session):
        return None

    # -- helpers -------------------------------------------------------------
    def _post_json(self, client, path, json_body=None, headers=None):
        try:
            return client.post(path, json=json_body, headers=headers)
        except httpx.HTTPError as exc:
            raise AdapterError(f"{type(exc).__name__}: {exc}", classify_exception(exc)) from exc

    def _get(self, client, path, headers=None):
        try:
            return client.get(path, headers=headers)
        except httpx.HTTPError as exc:
            raise AdapterError(f"{type(exc).__name__}: {exc}", classify_exception(exc)) from exc

    @staticmethod
    def _json_or_parse_error(resp, what):
        try:
            return resp.json()
        except ValueError as exc:
            raise AdapterError(f"{what} did not return JSON (HTTP {resp.status_code}).", "parse") from exc

    @staticmethod
    def kind_for_status(resp, message=""):
        if resp.status_code in (401, 403):
            return "auth"
        if resp.status_code >= 500:
            return "http_5xx"
        if resp.status_code >= 400:
            return "http_4xx"
        return "business"
