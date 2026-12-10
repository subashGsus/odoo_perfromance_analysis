#!/usr/bin/env python3
"""Live Stage-8 safe-stop smoke: start a 20-VU read-flow run, stop it mid-run,
verify results finalize as cancelled with measured counters preserved.
Env: PLATFORM_BASE, PLATFORM_ADMIN_USER/PASSWORD.
"""
import getpass
import os
import re
import sys
import time

import requests

TERMINAL = ("completed", "completed_with_warnings", "failed", "cancelled")


def main():
    base = os.environ.get("PLATFORM_BASE", "http://localhost:8000").rstrip("/")
    user = os.environ.get("PLATFORM_ADMIN_USER", "admin")
    password = os.environ.get("PLATFORM_ADMIN_PASSWORD") or getpass.getpass("Platform admin password: ")
    s = requests.Session()
    r = s.get(f"{base}/login/")
    csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', r.text)
    s.post(f"{base}/login/", data={"csrfmiddlewaretoken": csrf.group(1) if csrf else "",
                                   "username": user, "password": password},
           headers={"Referer": f"{base}/login/"})

    def api(method, path, **kwargs):
        headers = {"X-CSRFToken": s.cookies.get("csrftoken", ""), "Accept": "application/json"}
        resp = s.request(method, f"{base}{path}", headers=headers, **kwargs)
        try:
            return resp.status_code, resp.json()
        except ValueError:
            return resp.status_code, {}

    _, envs = api("GET", "/api/environments/?page_size=100")
    env = next(e for e in envs["data"]["results"] if e["name"] == "Local Odoo")
    _, groups = api("GET", f"/api/user-groups/?environment={env['id']}")
    group = next(g for g in groups["data"]["results"] if g["name"] == "HRMS All 300")
    _, scenarios = api("GET", "/api/scenarios/?page_size=100")
    scenario = next(x for x in scenarios["data"]["results"] if x["name"] == "HRMS Employee Daily Usage")
    status, payload = api("POST", "/api/load-testing/", json={
        "name": "SMOKE Stop-Test 20VU", "environment": env["id"], "scenario": scenario["id"],
        "user_group_ids": [group["id"]], "user_count": 20, "spawn_rate": 5,
        "duration_seconds": 600, "think_time_min": 1, "think_time_max": 2,
        "timeout_seconds": 15, "locustfile": "hrms"})
    config = payload["data"]
    _, payload = api("POST", "/api/executions/", json={"configuration": config["id"]})
    execution = payload["data"]
    status, payload = api("POST", f"/api/executions/{execution['id']}/start/", json={})
    print(f"start HTTP {status} status={payload.get('data', {}).get('status')}")
    time.sleep(18)
    _, payload = api("GET", f"/api/executions/{execution['id']}/")
    before = payload["data"]
    print(f"before stop: status={before['status']} spawned={before['spawned_users']} "
          f"auth={before['authenticated_users']} req={before['total_requests']}")
    status, payload = api("POST", f"/api/executions/{execution['id']}/stop/", json={})
    print(f"stop HTTP {status} -> {payload.get('data', {}).get('status')} message={payload.get('message')}")
    deadline = time.time() + 180
    final = {}
    while time.time() < deadline:
        _, payload = api("GET", f"/api/executions/{execution['id']}/")
        final = payload.get("data", {})
        if final.get("status") in TERMINAL:
            break
        time.sleep(5)
    print(f"final: status={final.get('status')} spawned={final.get('spawned_users')} "
          f"auth={final.get('authenticated_users')} req={final.get('total_requests')} "
          f"errors={final.get('total_errors')}")
    ok = final.get("status") == "cancelled" and (final.get("total_requests") or 0) > 0
    print("STOP SMOKE", "OK" if ok else "CHECK", f"(run_dir={final.get('run_dir')})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
