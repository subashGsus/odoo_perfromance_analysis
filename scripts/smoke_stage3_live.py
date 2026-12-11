#!/usr/bin/env python3
"""Live Stage-3 smoke against LOCAL Odoo (read-only login probe, no writes to Odoo data).

Flow: platform login -> create/reuse 'Local Odoo' environment -> create/reuse HRMS
connection with probe ANM001 (password read from the HR file at runtime, never
printed) -> run connection test (real authentication) -> ensure group
'HRMS All 300' contains all imported test users -> page smoke checks.

Env: PLATFORM_BASE (default http://localhost:8000), PLATFORM_ADMIN_USER (admin),
PLATFORM_ADMIN_PASSWORD (required), ODOO_BASE_URL (default http://localhost:8023),
TEST_USER_FILE (default C:\\Users\\Dinesh\\Downloads\\app password employee).
"""
import csv
import getpass
import json
import os
import sys

import requests


def main():
    base = os.environ.get("PLATFORM_BASE", "http://localhost:8000").rstrip("/")
    user = os.environ.get("PLATFORM_ADMIN_USER", "admin")
    password = os.environ.get("PLATFORM_ADMIN_PASSWORD") or getpass.getpass("Platform admin password: ")
    odoo_url = os.environ.get("ODOO_BASE_URL", "http://localhost:8023").rstrip("/")
    hr_file = os.environ.get("TEST_USER_FILE", r"C:\Users\Dinesh\Downloads\app password employee")
    probe_code = os.environ.get("PROBE_EMPLOYEE_CODE", "ANM001")

    probe_password = ""
    with open(hr_file, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if row["Employee ID"].strip() == probe_code:
                probe_password = row["App Password"]
                break
    if not probe_password:
        print(f"Probe employee {probe_code} not found in HR file.")
        return 1

    s = requests.Session()
    r = s.get(f"{base}/login/")
    csrf = s.cookies.get("csrftoken", "")
    # get215 token from form (cookie may be set after GET)
    import re
    m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', r.text)
    csrf = m.group(1) if m else csrf
    r = s.post(f"{base}/login/", data={"csrfmiddlewaretoken": csrf, "username": user, "password": password},
               headers={"Referer": f"{base}/login/"})
    if r.status_code != 200 or "Odoo Performance" not in r.text:
        print(f"Platform login failed (HTTP {r.status_code}).")
        return 1
    print("[ok] platform login")

    def api(method, path, **kwargs):
        headers = {"X-CSRFToken": s.cookies.get("csrftoken", ""), "Accept": "application/json"}
        resp = s.request(method, f"{base}{path}", headers=headers, **kwargs)
        try:
            payload = resp.json()
        except ValueError:
            payload = {"raw": resp.text[:300]}
        return resp.status_code, payload

    code_, envs = api("GET", "/api/environments/?page_size=100")
    env_list = envs.get("data", {}).get("results", [])
    env = next((e for e in env_list if e["name"] == "Local Odoo"), None)
    if env is None:
        status, payload = api("POST", "/api/environments/", json={
            "name": "Local Odoo", "base_url": odoo_url, "env_type": "Development",
            "odoo_version": "19", "default_auth_type": "employee_token"})
        env = payload.get("data", {})
        print(f"[{'ok' if status == 201 else 'FAIL'}] environment created HTTP {status}")
    else:
        print("[ok] environment exists")
    env_id = env.get("id")

    status, conns = api("GET", f"/api/connections/?environment={env_id}")
    conn_list = conns.get("data", {}).get("results", [])
    conn = next((c for c in conn_list if c["name"] == "HRMS Token (Local)"), None)
    if conn is None:
        status, payload = api("POST", "/api/connections/", json={
            "environment": env_id, "name": "HRMS Token (Local)", "auth_type": "employee_token",
            "probe_username": probe_code, "credential": probe_password,
            "timeout_seconds": 10, "is_default": True})
        conn = payload.get("data", {})
        print(f"[{'ok' if status == 201 else 'FAIL'}] connection created HTTP {status}")
    else:
        print("[ok] connection exists")

    status, payload = api("POST", f"/api/connections/{conn.get('id')}/test-connection/", json={})
    results = payload.get("data", {}).get("results", {})
    print(f"[{'ok' if results.get('overall') == 'passed' else 'CHECK'}] connection test overall="
          f"{results.get('overall')} (HTTP {status})")
    for probe in results.get("probes", []):
        print(f"    - {probe['key']}: ok={probe['ok']} kind={probe['error_kind']} "
              f"ms={probe['latency_ms']} :: {probe['message'][:120]}")

    # collect all test user ids (paginated)
    ids, page = [], 1
    while True:
        status, payload = api("GET", f"/api/test-users/?environment={env_id}&page_size=200&page={page}")
        data = payload.get("data", {})
        ids.extend(item["id"] for item in data.get("results", []))
        if not data.get("next"):
            break
        page += 1
    print(f"[info] test users in platform DB for env: {len(ids)}")

    status, groups = api("GET", f"/api/user-groups/?environment={env_id}")
    group_list = groups.get("data", {}).get("results", [])
    group = next((g for g in group_list if g["name"] == "HRMS All 300"), None)
    if group is None and ids:
        status, payload = api("POST", "/api/user-groups/", json={
            "environment": env_id, "name": "HRMS All 300", "modules": "HRMS",
            "description": "All imported ANM employees (pilot group)."})
        group = payload.get("data", {})
        print(f"[{'ok' if status == 201 else 'FAIL'}] group created HTTP {status}")
    if group and ids:
        status, payload = api("PUT", f"/api/user-groups/{group['id']}/members/", json={"user_ids": ids})
        print(f"[{'ok' if status == 200 else 'FAIL'}] group members set HTTP {status} "
              f"count={payload.get('data', {}).get('user_count')}")

    for path, needle in [("/environments/", "Local Odoo"), ("/test-users/", "ANM001"),
                         ("/user-groups/", "HRMS All 300")]:
        resp = s.get(f"{base}{path}")
        print(f"[{'ok' if resp.status_code == 200 and needle in resp.text else 'CHECK'}] "
              f"page {path} HTTP {resp.status_code} contains'{needle}'={needle in resp.text}")
    print("SMOKE DONE (no passwords printed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
