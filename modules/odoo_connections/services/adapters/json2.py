"""(c) Odoo JSON-2 API — configurable model/method call authenticated by API key.

Defaults are deliberately explicit-config driven (model/method/payload/header);
verify against your odoo.sh JSON-2 settings when this adapter is first used
against a real target (only the probe/auth paths are exercised here).
"""
from .base import AdapterError, AuthSession, BaseOdooAdapter


class Json2Adapter(BaseOdooAdapter):
    auth_type = "json2"

    def _call_target(self):
        model = self.config.get("model", "res.users")
        method = self.config.get("method", "search_read")
        return self.config.get("endpoint") or f"/json2/{model}/{method}"

    def _headers(self, credential):
        header_name = self.config.get("header_name", "Authorization")
        template = self.config.get("header_template", "Bearer {credential}")
        return {header_name: template.replace("{credential}", credential or "")}

    def check_login_endpoint(self):
        path = self._call_target()
        try:
            with self._client() as client:
                resp = client.post(path, json={})
            if resp.status_code == 404:
                return False, "http_4xx", f"JSON-2 endpoint {path} returned 404 (JSON-2 disabled or wrong model/method)."
            return True, "ok", f"JSON-2 endpoint {path} responded HTTP {resp.status_code}."
        except Exception as exc:
            from .base import classify_exception
            import httpx
            if isinstance(exc, httpx.HTTPError):
                return False, classify_exception(exc), f"{type(exc).__name__}: {exc}"
            return False, "business", str(exc)

    def _call(self, credential):
        payload = self.config.get("payload") or {"domain": [], "fields": ["id", "name"], "limit": 1}
        with self._client() as client:
            return self._post_json(client, self._call_target(), payload, headers=self._headers(credential))

    def authenticate(self, identity):
        resp = self._call(identity.get("password", ""))
        if resp.status_code == 200:
            return AuthSession(auth_type=self.auth_type, base_url=self.base_url,
                               identifier=identity.get("identifier", ""),
                               token=identity.get("password", ""))
        raise AdapterError(f"JSON-2 call failed with HTTP {resp.status_code}.",
                           self.kind_for_status(resp))

    def authenticated_check(self, session):
        resp = self._call(session.token)
        if resp.status_code == 200:
            return True, "JSON-2 call succeeded with the configured credential."
        return False, f"JSON-2 check call returned HTTP {resp.status_code}."
