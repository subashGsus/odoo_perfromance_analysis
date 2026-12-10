"""(d) Other explicitly configured custom API (login payload + token path in config)."""
from .base import AdapterError, AuthSession, BaseOdooAdapter


def _get_dotted(payload, dotted):
    current = payload
    for part in (dotted or "").split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


class CustomApiAdapter(BaseOdooAdapter):
    auth_type = "custom_api"

    def _fill(self, template, identity):
        out = {}
        for key, value in (template or {}).items():
            text = str(value)
            text = text.replace("{identifier}", identity.get("identifier", ""))
            text = text.replace("{password}", identity.get("password", ""))
            out[key] = text
        return out

    def check_login_endpoint(self):
        login = self.config.get("login_url") or self.endpoint("login_endpoint", "")
        if not login:
            return False, "config_missing", "Custom API login_url is not configured."
        try:
            with self._client() as client:
                resp = client.request("POST", login, json={})
            if resp.status_code == 404:
                return False, "http_4xx", f"Custom login endpoint {login} returned 404."
            return True, "ok", f"Custom login endpoint responded HTTP {resp.status_code}."
        except Exception as exc:
            from .base import classify_exception
            import httpx
            if isinstance(exc, httpx.HTTPError):
                return False, classify_exception(exc), f"{type(exc).__name__}: {exc}"
            return False, "business", str(exc)

    def authenticate(self, identity):
        login = self.config.get("login_url") or self.endpoint("login_endpoint", "")
        if not login:
            raise AdapterError("Custom API login_url is not configured.", "config_missing")
        template = self.config.get("payload_template") or {"username": "{identifier}", "password": "{password}"}
        body = self._fill(template, identity)
        method = (self.config.get("login_method") or "POST").upper()
        with self._client() as client:
            try:
                resp = client.request(method, login, json=body)
            except Exception as exc:
                from .base import classify_exception
                import httpx
                if isinstance(exc, httpx.HTTPError):
                    raise AdapterError(f"{type(exc).__name__}: {exc}", classify_exception(exc)) from exc
                raise
        payload = self._json_or_parse_error(resp, "Custom API login")
        token = _get_dotted(payload, self.config.get("token_path", "token"))
        status_field = self.config.get("success_status_field")
        status_ok = True
        if status_field:
            status_ok = _get_dotted(payload, status_field) == self.config.get("success_status_value", "ok")
        if resp.status_code == 200 and token and status_ok:
            return AuthSession(auth_type=self.auth_type, base_url=self.base_url,
                               identifier=identity.get("identifier", ""), token=str(token))
        message = payload.get("message") or f"Custom API login failed with HTTP {resp.status_code}."
        kind = "auth" if resp.status_code in (401, 403) else self.kind_for_status(resp, str(message))
        raise AdapterError(str(message), kind)

    def authenticated_check(self, session):
        me = self.config.get("me_url") or self.endpoint("me_endpoint", "")
        if not me:
            return bool(session.token), "Token obtained (no me endpoint configured to verify)."
        header_name = self.config.get("auth_header_name", "Authorization")
        template = self.config.get("auth_header_template", "Bearer {token}")
        headers = {header_name: template.replace("{token}", session.token)}
        with self._client() as client:
            resp = self._get(client, me, headers=headers)
        return resp.status_code == 200, f"Authenticated check returned HTTP {resp.status_code}."
