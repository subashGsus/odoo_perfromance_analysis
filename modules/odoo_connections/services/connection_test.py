"""Connection test: 6 probes, real authentication — never just a URL ping.

1 url_reachable            4 authenticated_api_access
2 login_endpoint_exists    5 session_or_token_created
3 authentication_succeeds  (+ per-probe latency; timeout vs auth distinguished)
Overall PASS only if probes 1-5 all pass. Results persist on the connection
and roll up to the environment's connection_status. No secrets in results:
only a masked fingerprint of the created session/token.
"""
import time
from datetime import datetime, timezone as dt_timezone

from modules.audit_logs.services.audit import record_audit
from modules.core.encryption import CredentialCipher
from modules.environments.models import ConnectionStatus
from modules.odoo_connections.models import TestStatus

from .adapters import AdapterError, get_adapter
from .credentials import decrypt_credential

PROBE_DEFS = [
    ("url_reachable", "URL reachable"),
    ("login_endpoint_exists", "Login endpoint exists"),
    ("authentication_succeeds", "Authentication actually succeeds"),
    ("authenticated_api_access", "Authenticated API access works"),
    ("session_or_token_created", "Session/token created"),
]


def build_adapter_for_connection(connection, transport=None):
    config = {}
    auth_config = connection.auth_config
    if auth_config is not None:
        config.update(auth_config.config or {})
        if auth_config.login_endpoint:
            config["login_endpoint"] = auth_config.login_endpoint
        if auth_config.me_endpoint:
            config["me_endpoint"] = auth_config.me_endpoint
        if auth_config.token_header:
            config["token_header"] = auth_config.token_header
    return get_adapter(
        connection.auth_type, connection.effective_base_url, config=config,
        timeout=connection.timeout_seconds, verify_tls=connection.verify_tls,
        transport=transport,
    )


def _probe(key, label, ok, error_kind="ok", message="", latency_ms=None, skipped=False):
    return {
        "key": key, "label": label, "ok": bool(ok), "skipped": bool(skipped),
        "error_kind": error_kind, "message": message,
        "latency_ms": round(latency_ms, 1) if latency_ms is not None else None,
    }


def _timed(fn):
    start = time.perf_counter()
    try:
        result = fn()
        return result, (time.perf_counter() - start) * 1000
    except AdapterError as exc:
        return (False, exc.error_kind, exc.message), (time.perf_counter() - start) * 1000


def run_connection_test(connection, actor=None, request=None, transport=None, adapter=None):
    adapter = adapter or build_adapter_for_connection(connection, transport=transport)
    by_key = {key: label for key, label in PROBE_DEFS}
    probes = []

    (ok, kind, msg), ms = _timed(adapter.check_reachable)
    probes.append(_probe("url_reachable", by_key["url_reachable"], ok, kind, msg, ms))
    if not ok:
        for key, label in PROBE_DEFS[1:]:
            probes.append(_probe(key, label, False, kind, f"Skipped: {msg}", skipped=True))
        return _finalize(connection, probes, actor, request)

    (ok, kind, msg), ms = _timed(adapter.check_login_endpoint)
    probes.append(_probe("login_endpoint_exists", by_key["login_endpoint_exists"], ok, kind, msg, ms))

    identifier = connection.probe_username or ""
    try:
        password = decrypt_credential(connection.credential_encrypted)
    except Exception as exc:  # wrong/rotated ENCRYPTION_KEY etc.
        password = ""
        credential_error = str(exc)
    else:
        credential_error = ""

    if not identifier or not password:
        detail = credential_error or "No probe identity configured (username/credential empty on the connection)."
        for key, label in PROBE_DEFS[2:]:
            probes.append(_probe(key, label, False, "config_missing", detail, skipped=True))
        return _finalize(connection, probes, actor, request)

    session = None
    auth_error = None
    start = time.perf_counter()
    try:
        session = adapter.authenticate({"identifier": identifier, "password": password})
        auth_ms = (time.perf_counter() - start) * 1000
        probes.append(_probe("authentication_succeeds", by_key["authentication_succeeds"], True,
                             "ok", f"Authenticated as '{identifier}'.", auth_ms))
    except AdapterError as exc:
        auth_ms = (time.perf_counter() - start) * 1000
        auth_error = exc
        probes.append(_probe("authentication_succeeds", by_key["authentication_succeeds"], False,
                             exc.error_kind, exc.message, auth_ms))

    if session is None:
        for key, label in PROBE_DEFS[3:]:
            probes.append(_probe(key, label, False, auth_error.error_kind,
                                 f"Skipped: authentication failed ({auth_error.message})", skipped=True))
        return _finalize(connection, probes, actor, request)

    (ok, msg), ms = _timed(lambda: adapter.authenticated_check(session))
    probes.append(_probe("authenticated_api_access", by_key["authenticated_api_access"], ok,
                         "ok" if ok else "auth", msg, ms))

    has_credential = bool(session.token or session.cookies)
    fingerprint = ""
    if session.token:
        fingerprint = CredentialCipher.fingerprint(session.token)
    elif session.cookies:
        fingerprint = CredentialCipher.fingerprint(",".join(sorted(session.cookies.values())))
    probes.append(_probe(
        "session_or_token_created", by_key["session_or_token_created"], has_credential,
        "ok" if has_credential else "business",
        (f"{'Token' if session.token else 'Session cookies'} created (masked fingerprint {fingerprint})."
         if has_credential else "Login returned no token/cookies.")))
    return _finalize(connection, probes, actor, request)


def _finalize(connection, probes, actor, request):
    overall_passed = all(p["ok"] and not p["skipped"] for p in probes[:5])
    now = datetime.now(dt_timezone.utc)
    connection.last_test_status = TestStatus.PASSED if overall_passed else TestStatus.FAILED
    connection.last_tested_at = now
    connection.last_test_results = {
        "overall": "passed" if overall_passed else "failed",
        "tested_at": now.isoformat(),
        "base_url": connection.effective_base_url,
        "auth_type": connection.auth_type,
        "probes": probes,
    }
    connection.save(update_fields=["last_test_status", "last_tested_at", "last_test_results", "updated_at"])

    environment = connection.environment
    environment.connection_status = ConnectionStatus.OK if overall_passed else ConnectionStatus.FAILED
    environment.last_tested_at = now
    environment.save(update_fields=["connection_status", "last_tested_at", "updated_at"])

    record_audit(actor, "connection.tested", "odoo_connections.OdooConnection", connection.pk,
                 f"Connection test {'PASSED' if overall_passed else 'FAILED'} for '{connection.name}' "
                 f"({connection.environment.name}); probes=" +
                 ", ".join(f"{p['key']}={p['error_kind']}" for p in probes),
                 metadata={"overall": connection.last_test_results["overall"]}, request=request)
    return connection.last_test_results
