"""(b) Normal Odoo Web Login — /web/login CSRF + session cookie (real res.users)."""
import re

from .base import AdapterError, AuthSession, BaseOdooAdapter

_INPUT_RE = re.compile(r"<input[^>]*>", re.IGNORECASE)
_ATTR_RE = re.compile(r'(\w+)\s*=\s*"([^"]*)"')


def _hidden_fields(html):
    fields = {}
    for tag in _INPUT_RE.findall(html or ""):
        attrs = dict(_ATTR_RE.findall(tag))
        if attrs.get("name"):
            fields[attrs["name"]] = attrs.get("value", "")
    return fields


class WebSessionAdapter(BaseOdooAdapter):
    auth_type = "web_session"
    default_login_endpoint = "/web/login"
    default_me_endpoint = "/web"

    def authenticate(self, identity):
        login = self.endpoint("login_endpoint", self.default_login_endpoint)
        with self._client() as client:
            get_resp = self._get(client, login)
            if get_resp.status_code >= 400:
                raise AdapterError(
                    f"Login page GET {login} returned HTTP {get_resp.status_code}.",
                    self.kind_for_status(get_resp))
            csrf = _hidden_fields(get_resp.text).get("csrf_token", "")
            data = {
                "login": identity.get("identifier", ""),
                "password": identity.get("password", ""),
                "csrf_token": csrf,
                "redirect": self.config.get("redirect", "/web"),
            }
            try:
                resp = client.post(login, data=data)
            except Exception as exc:
                from httpx import HTTPError
                from .base import classify_exception
                if isinstance(exc, HTTPError):
                    raise AdapterError(f"{type(exc).__name__}: {exc}", classify_exception(exc)) from exc
                raise
            cookies = {c.name: c.value for c in client.cookies.jar}
            final_path = resp.url.path if resp.url else ""
            if "session_id" in cookies and final_path != "/web/login":
                return AuthSession(auth_type=self.auth_type, base_url=self.base_url,
                                   identifier=identity.get("identifier", ""), cookies=cookies)
            if final_path == "/web/login" or resp.status_code >= 400:
                raise AdapterError("Odoo web login rejected the credentials (returned to login page).", "auth")
            raise AdapterError("Web login did not establish a session cookie.", "business")

    def authenticated_check(self, session):
        me = self.endpoint("me_endpoint", self.default_me_endpoint)
        with self._client() as client:
            for name, value in (session.cookies or {}).items():
                client.cookies.set(name, value)
            resp = self._get(client, me)
        final_path = resp.url.path if resp.url else ""
        if resp.status_code == 200 and final_path != "/web/login":
            return True, "Session accepted (no redirect back to login)."
        return False, f"Session check GET {me} ended at {final_path or '?'} HTTP {resp.status_code}."

    def logout(self, session):
        logout_path = self.config.get("logout_endpoint", "/web/session/logout")
        try:
            with self._client() as client:
                for name, value in (session.cookies or {}).items():
                    client.cookies.set(name, value)
                self._get(client, logout_path)
        except AdapterError:
            pass
