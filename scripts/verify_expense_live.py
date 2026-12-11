#!/usr/bin/env python3
"""Live check: does the Odoo expense API (Stage-4 file) actually respond on Local Odoo?

Run: python manage.py shell -c "exec(open('scripts/verify_expense_live.py').read())"
Uses the platform's stored probe identity (ANM001) — password/token never printed.
If categories work, creates ONE probe expense (LOADTEST, amount 100) for proof.
"""
import json
from datetime import date

import httpx

from modules.environments.models import OdooEnvironment
from modules.odoo_connections.services.connection_test import build_adapter_for_connection
from modules.odoo_connections.services.credentials import decrypt_credential

env = OdooEnvironment.objects.get(name="Local Odoo")
connection = env.connections.filter(is_default=True, is_deleted=False).first() \
    or env.connections.filter(is_deleted=False).first()
print(f"connection: {connection.name} -> {connection.effective_base_url} (probe {connection.probe_username})")
adapter = build_adapter_for_connection(connection)
identity = {"identifier": connection.probe_username,
            "password": decrypt_credential(connection.credential_encrypted)}
session = adapter.authenticate(identity)
print(f"login: OK as {identity['identifier']} (token masked)")

client = httpx.Client(base_url=connection.effective_base_url, headers=session.auth_headers(),
                      timeout=15.0, verify=connection.verify_tls)


def show(label, method, path, **kwargs):
    resp = client.request(method, path, headers=session.auth_headers(), **kwargs)
    try:
        payload = resp.json()
    except ValueError:
        payload = {"raw": resp.text[:200]}
    print(f"{label}: HTTP {resp.status_code} :: {json.dumps(payload, default=str)[:400]}")
    return resp, payload


show("expense-categories", "GET", "/api/v1/hrms/expense-categories")
show("my expenses", "GET", "/api/v1/hrms/expenses")
show("leave types", "GET", "/api/v1/hrms/leaves/types")
show("my leaves (known-bug check)", "GET", "/api/v1/hrms/leaves")

resp, payload = client.get("/api/v1/hrms/expense-categories", headers=session.auth_headers()), None
try:
    payload = resp.json()
except ValueError:
    payload = {}
categories = payload.get("categories") or []
if resp.status_code == 200 and categories:
    show("apply ONE probe expense", "POST", "/api/v1/hrms/expenses/apply", json={
        "description": "LOADTEST probe stage8",
        "date": date.today().isoformat(),
        "category_id": categories[0]["id"],
        "amount": 100,
    })
else:
    print("SKIP probe expense: expense API not answering yet (see summary).")
print("VERIFY DONE")
