"""(a) Custom Employee API Login — kankriya_hrms token auth (per-employee Bearer).

POST /api/v1/hrms/auth/login {employee_code, password}
→ {status:"ok", token, expires_at, employee:{...}}   (flat envelope, normalized here)
One token per employee server-side: every login overwrites the previous one.
"""
from .base import AdapterError, AuthSession, BaseOdooAdapter


class EmployeeTokenAdapter(BaseOdooAdapter):
    auth_type = "employee_token"
    default_login_endpoint = "/api/v1/hrms/auth/login"
    default_me_endpoint = "/api/v1/hrms/auth/me"

    def check_login_endpoint(self):
        login = self.endpoint("login_endpoint", self.default_login_endpoint)
        try:
            with self._client() as client:
                resp = client.post(login, json={})
            if resp.status_code == 404:
                return False, "http_4xx", f"Login endpoint {login} returned 404."
            if resp.status_code >= 500:
                return False, "http_5xx", f"Login endpoint responded HTTP {resp.status_code}."
            return True, "ok", f"Login endpoint {login} responded HTTP {resp.status_code} (validation/auth reject expected for empty body)."
        except Exception as exc:  # httpx errors classified by base helper via AdapterError path
            from .base import classify_exception
            import httpx
            if isinstance(exc, httpx.HTTPError):
                return False, classify_exception(exc), f"{type(exc).__name__}: {exc}"
            return False, "business", str(exc)

    def authenticate(self, identity):
        login = self.endpoint("login_endpoint", self.default_login_endpoint)
        body = {"employee_code": identity.get("identifier", ""), "password": identity.get("password", "")}
        with self._client() as client:
            resp = self._post_json(client, login, body)
        payload = self._json_or_parse_error(resp, "HRMS login")
        if resp.status_code == 200 and payload.get("status") == "ok" and payload.get("token"):
            return AuthSession(
                auth_type=self.auth_type, base_url=self.base_url,
                identifier=identity.get("identifier", ""), token=payload["token"],
                expires_at=str(payload.get("expires_at") or ""),
                employee_name=str((payload.get("employee") or {}).get("name") or ""),
            )
        message = payload.get("message") or f"HRMS login failed with HTTP {resp.status_code}."
        kind = "auth" if resp.status_code in (401, 403) else self.kind_for_status(resp, message)
        raise AdapterError(message, kind)

    def authenticated_check(self, session):
        me = self.endpoint("me_endpoint", self.default_me_endpoint)
        with self._client() as client:
            resp = self._get(client, me, headers=session.auth_headers())
        if resp.status_code != 200:
            return False, f"Authenticated check GET {me} returned HTTP {resp.status_code}."
        payload = self._json_or_parse_error(resp, "HRMS /auth/me")
        if payload.get("status") == "ok":
            return True, "Token accepted by /auth/me."
        return False, f"/auth/me returned status={payload.get('status')!r}."

    def logout(self, session):
        logout_path = self.config.get("logout_endpoint", "/api/v1/hrms/auth/logout")
        try:
            with self._client() as client:
                self._post_json(client, logout_path, {}, headers=session.auth_headers())
        except AdapterError:
            pass  # best-effort only
