#!/usr/bin/env python3
"""Live Stage-4 smoke: pages + a REAL API test-case run against local Odoo.

Requires: platform server on PLATFORM_BASE (default http://localhost:8000),
seed_hrms_apis + seed_scenarios already run, Stage-3 default connection exists.
Creates one throwaway API test case (Leave Balance, probe identity) and runs it.
Env: PLATFORM_ADMIN_USER (admin), PLATFORM_ADMIN_PASSWORD (required).
"""
import getpass
import os
import re
import sys

import requests


def main():
    base = os.environ.get("PLATFORM_BASE", "http://localhost:8000").rstrip("/")
    user = os.environ.get("PLATFORM_ADMIN_USER", "admin")
    password = os.environ.get("PLATFORM_ADMIN_PASSWORD") or getpass.getpass("Platform admin password: ")
    s = requests.Session()
    r = s.get(f"{base}/login/")
    csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', r.text)
    r = s.post(f"{base}/login/", data={"csrfmiddlewaretoken": csrf.group(1) if csrf else "",
                                       "username": user, "password": password},
               headers={"Referer": f"{base}/login/"})
    if "Odoo Performance" not in r.text:
        print("platform login FAILED")
        return 1
    print("[ok] platform login")

    def api(method, path, **kwargs):
        headers = {"X-CSRFToken": s.cookies.get("csrftoken", ""), "Accept": "application/json"}
        resp = s.request(method, f"{base}{path}", headers=headers, **kwargs)
        try:
            return resp.status_code, resp.json()
        except ValueError:
            return resp.status_code, {"raw": resp.text[:200]}

    status, envs = api("GET", "/api/environments/?page_size=100")
    env = next((e for e in envs.get("data", {}).get("results", []) if e["name"] == "Local Odoo"), None)
    status, eps = api("GET", f"/api/api-registry/?environment={env['id']}&page_size=200")
    results = eps.get("data", {}).get("results", [])
    print(f"[info] registry endpoints for Local Odoo: {len(results)} "
          f"(active={sum(1 for e in results if e['is_active'])})")
    balance = next((e for e in results if e["path"] == "/api/v1/hrms/leaves/balance" and e["method"] == "GET"), None)

    status, payload = api("POST", "/api/api-tests/", json={
        "name": "SMOKE Leave Balance (live)", "environment": env["id"], "endpoint": balance["id"],
        "expected_status": 200, "timeout_seconds": 15})
    case = payload.get("data", {})
    print(f"[{'ok' if status == 201 else 'FAIL'}] test case created HTTP {status}")
    if case.get("id"):
        status, payload = api("POST", f"/api/api-tests/{case['id']}/run/", json={})
        result = payload.get("data", {})
        print(f"[{'ok' if result.get('ok') else 'CHECK'}] LIVE run via probe identity: "
              f"ok={result.get('ok')} HTTP {result.get('status_code')} "
              f"latency={result.get('latency_ms')}ms kind={result.get('error_kind')}")
        print(f"    excerpt: {(result.get('response_excerpt') or '')[:200]}")

    status, scenarios = api("GET", "/api/scenarios/?page_size=100")
    names = [x["name"] for x in scenarios.get("data", {}).get("results", [])]
    print(f"[info] scenarios: {names}")

    for path, needle in [("/api-registry/", "/api/v1/hrms/auth/login"),
                         ("/api-tests/", "Leave Balance"),
                         ("/scenarios/", "HRMS Apply Flow"),
                         ("/hrms/config/", "HRMS endpoints"),
                         ("/manufacturing/config/", "Safety rules")]:
        resp = s.get(f"{base}{path}")
        ok = resp.status_code == 200 and needle in resp.text
        print(f"[{'ok' if ok else 'CHECK'}] page {path} HTTP {resp.status_code} contains={needle in resp.text}")
    print("SMOKE DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
