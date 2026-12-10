#!/usr/bin/env python3
"""Live Stage-5 pilot smoke: create config+execution via API, start Locust, poll to completion.

Env: PLATFORM_BASE (http://localhost:8000), PLATFORM_ADMIN_USER/PASSWORD,
VU_COUNT (20), SPAWN_RATE (5), DURATION (45), THINK_MIN/MAX (1/2),
SCENARIO_NAME (HRMS Apply Flow), GROUP_NAME (HRMS All 300).
Writes LOADTEST-tagged records for the allocated test employees in Odoo
(that is the pilot's purpose — local/test DB only).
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
    vu = int(os.environ.get("VU_COUNT", "20"))
    spawn = int(os.environ.get("SPAWN_RATE", "5"))
    duration = int(os.environ.get("DURATION", "45"))
    think_min = float(os.environ.get("THINK_MIN", "1"))
    think_max = float(os.environ.get("THINK_MAX", "2"))
    scenario_name = os.environ.get("SCENARIO_NAME", "HRMS Apply Flow")
    group_name = os.environ.get("GROUP_NAME", "HRMS All 300")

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
            return resp.status_code, {"raw": resp.text[:300]}

    _, envs = api("GET", "/api/environments/?page_size=100")
    env = next(e for e in envs["data"]["results"] if e["name"] == "Local Odoo")
    _, groups = api("GET", f"/api/user-groups/?environment={env['id']}&page_size=100")
    group = next(g for g in groups["data"]["results"] if g["name"] == group_name)
    _, scenarios = api("GET", "/api/scenarios/?page_size=100")
    scenario = next(x for x in scenarios["data"]["results"] if x["name"] == scenario_name)
    _, eps = api("GET", f"/api/api-registry/?environment={env['id']}&page_size=200")
    expense_eps = [e for e in eps["data"]["results"] if e["requires_odoo_deployment"]]
    print(f"[info] env={env['name']} group={group_name} scenario={scenario_name} "
          f"expense endpoints active={sum(1 for e in expense_eps if e['is_active'])}/{len(expense_eps)} "
          "(0 = Odoo expense file not deployed yet; expense step will 404)")

    status, payload = api("POST", "/api/load-testing/", json={
        "name": f"SMOKE Pilot {vu}VU", "environment": env["id"], "scenario": scenario["id"],
        "user_group_ids": [group["id"]], "user_count": vu, "spawn_rate": spawn,
        "duration_seconds": duration, "think_time_min": think_min, "think_time_max": think_max,
        "timeout_seconds": 15, "locustfile": "hrms"})
    config = payload.get("data", {})
    print(f"[{'ok' if status == 201 else 'FAIL'}] configuration created HTTP {status} {payload.get('message','')}")
    if status != 201:
        return 1
    status, payload = api("POST", "/api/executions/", json={"configuration": config["id"]})
    execution = payload.get("data", {})
    print(f"[{'ok' if status == 201 else 'FAIL'}] execution draft HTTP {status} id={execution.get('id')}")
    if status != 201:
        return 1
    status, payload = api("POST", f"/api/executions/{execution['id']}/start/", json={})
    print(f"[{'ok' if status == 200 else 'FAIL'}] start HTTP {status} {payload.get('message','')}")
    if status != 200:
        return 1

    deadline = time.time() + duration + 240
    last_status = ""
    while time.time() < deadline:
        _, payload = api("GET", f"/api/executions/{execution['id']}/")
        data = payload.get("data", {})
        line = (f"status={data.get('status')} spawned={data.get('spawned_users')} "
                f"auth={data.get('authenticated_users')} login_fail={data.get('login_failures')} "
                f"req={data.get('total_requests')} err={data.get('total_errors')}")
        if line != last_status:
            print(f"  {line}")
            last_status = line
        if data.get("status") in TERMINAL:
            break
        time.sleep(5)

    _, payload = api("GET", f"/api/executions/{execution['id']}/")
    data = payload.get("data", {})
    print(f"[result] status={data.get('status')} planned={data.get('planned_users')} "
          f"spawned={data.get('spawned_users')} authenticated={data.get('authenticated_users')} "
          f"login_failures={data.get('login_failures')} requests={data.get('total_requests')} "
          f"errors={data.get('total_errors')} run_dir={data.get('run_dir')}")
    resp = s.get(f"{base}/executions/{execution['id']}/results/")
    print(f"[{'ok' if resp.status_code == 200 and 'API-wise' in resp.text else 'CHECK'}] "
          f"results page HTTP {resp.status_code}")
    resp = s.get(f"{base}/executions/{execution['id']}/live/")
    print(f"[{'ok' if resp.status_code == 200 else 'CHECK'}] live page HTTP {resp.status_code}")
    return 0 if data.get("status") in TERMINAL else 1


if __name__ == "__main__":
    sys.exit(main())
