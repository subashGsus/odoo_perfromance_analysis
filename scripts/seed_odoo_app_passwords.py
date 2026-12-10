#!/usr/bin/env python3
"""
Seed Odoo App Passwords for test employees (HRMS performance platform).

Source file : HR-provided CSV with header
              Employee Name,Email,Phone Number,Employee ID,App Password,Odoo ID,Status
              (one row per employee, EACH employee has a DIFFERENT app password)
Target      : hr.employee in Odoo — sets `app_access_enabled=True` and
              `app_password` (the model's inverse method hashes it automatically,
              see kankriya_hrms/models/hr_employee_inherit.py _inverse_app_password).

Lookup order per row (works on local Odoo AND odoo.sh where IDs differ):
  1. search hr.employee by employee_code = Employee ID
  2. if not found and Odoo ID present: browse that ID and verify code matches
  3. if still not found: create only when --create is given, else row error

Safety:
  * Passwords are read from the CSV at runtime — never hardcoded, never printed,
    never written to the report. Admin password comes from env/getpass only
    (never CLI arg, which would be visible in process lists).
  * Default mode without --db is a safe --dry-run style validation.

Stdlib only (xmlrpc/csv/urllib) — runs anywhere Python 3.10+ runs.

Examples (PowerShell):
  # 1) validate the file only (no Odoo connection, passwords masked):
  python scripts/seed_odoo_app_passwords.py --file "C:\\Users\\Dinesh\\Downloads\\app password employee" --dry-run

  # 2) real run against local Odoo (admin password prompted securely):
  $env:ODOO_ADMIN_LOGIN="admin"
  python scripts/seed_odoo_app_passwords.py --file "C:\\Users\\Dinesh\\Downloads\\app password employee" `
      --url http://localhost:8023 --db <DBNAME> --report seed_report.csv

  # 3) pilot subset + login verification (first 5 employees, real API login check):
  ... --limit 5 --verify-first 5
"""
import argparse
import csv
import getpass
import json
import os
import sys
import urllib.request
import xmlrpc.client

HEADER_MAP = {
    "employee name": "name",
    "name": "name",
    "email": "email",
    "phone number": "phone",
    "employee id": "code",
    "employee_code": "code",
    "app password": "password",
    "password": "password",
    "odoo id": "odoo_id",
    "status": "status",
}


def load_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        rows = [r for r in reader if any(c.strip() for c in r)]
    if not rows:
        raise SystemExit(f"Empty file: {path}")
    header = [HEADER_MAP.get(h.strip().lower(), h.strip().lower()) for h in rows[0]]
    for needed in ("name", "code", "password"):
        if needed not in header:
            raise SystemExit(f"Missing required column '{needed}' in header: {rows[0]}")
    records, seen = [], set()
    errors = []
    for lineno, raw in enumerate(rows[1:], start=2):
        rec = dict(zip(header, [c.strip() for c in raw]))
        code = rec.get("code", "")
        if not code:
            errors.append((lineno, "", "empty Employee ID"))
            continue
        if code in seen:
            errors.append((lineno, code, "duplicate Employee ID"))
            continue
        seen.add(code)
        if not rec.get("password"):
            errors.append((lineno, code, "empty App Password"))
            continue
        odoo_id = rec.get("odoo_id", "")
        rec["_odoo_id"] = int(odoo_id) if odoo_id.isdigit() else None
        rec["_line"] = lineno
        records.append(rec)
    return records, errors


def summarize(records, errors, label=""):
    if records:
        codes = [r["code"] for r in records]
        odoos = [r["_odoo_id"] for r in records if r["_odoo_id"]]
        print(f"{label}valid rows: {len(records)} | codes: {codes[0]} .. {codes[-1]}"
              + (f" | Odoo IDs in file: {min(odoos)}..{max(odoos)}" if odoos else " | no Odoo IDs in file"))
        print(f"passwords: {len({r['password'] for r in records})} unique, "
              f"lengths {min(len(r['password']) for r in records)}-{max(len(r['password']) for r in records)} (masked: ********)")
    if errors:
        print(f"row errors: {len(errors)}")
        for line, code, msg in errors[:20]:
            print(f"  line {line} code={code or '-'}: {msg}")


class OdooClient:
    def __init__(self, url, db, login, password):
        self.url = url.rstrip("/")
        self.db = db
        self.common = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common")
        self.objects = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object")
        self.uid = self.common.authenticate(db, login, password, {})
        if not self.uid:
            raise SystemExit("Odoo authentication FAILED — check --db / ODOO_ADMIN_LOGIN / password.")
        self._password = password

    def execute(self, model, method, *args, **kwargs):
        return self.objects.execute_kw(self.db, self.uid, self._password, model, method, args, kwargs)

    def find_by_code(self, code):
        # NOTE: RPC args must be a FLAT domain [("f","=",v)] — an extra
        # nesting level [[("f","=",v)]] is rejected by Odoo 19's Domain parser.
        found = self.execute("hr.employee", "search_read",
                             [("employee_code", "=", code)],
                             fields=["name", "employee_code", "app_password_set"], limit=1)
        return found[0] if found else None

    def browse_check(self, rec_id, code):
        found = self.execute("hr.employee", "search_read",
                             [("id", "=", rec_id), ("employee_code", "=", code)],
                             fields=["name", "employee_code", "app_password_set"], limit=1)
        return found[0] if found else None

    def apply_password(self, rec, create_missing):
        emp = self.find_by_code(rec["code"])
        action = "updated"
        if not emp and rec["_odoo_id"]:
            emp = self.browse_check(rec["_odoo_id"], rec["code"])
            action = "updated_by_file_id"
        if not emp:
            if not create_missing:
                return None, "not_found_in_odoo"
            vals = {"name": rec["name"], "employee_code": rec["code"],
                    "app_access_enabled": True, "app_password": rec["password"]}
            if rec.get("email"):
                vals["work_email"] = rec["email"]
            new_id = self.execute("hr.employee", "create", vals)
            return new_id, "created"
        self.execute("hr.employee", "write", [emp["id"]],
                     {"app_access_enabled": True, "app_password": rec["password"]})
        return emp["id"], action

    def password_set(self, rec_id):
        found = self.execute("hr.employee", "read", [rec_id], fields=["app_password_set"])
        return bool(found and found[0].get("app_password_set"))

    def verify_login(self, code, password):
        body = json.dumps({"employee_code": code, "password": password}).encode()
        req = urllib.request.Request(f"{self.url}/api/v1/hrms/auth/login", data=body,
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                payload = json.loads(resp.read().decode())
            return bool(payload.get("token"))
        except Exception:
            return False


def main():
    ap = argparse.ArgumentParser(description="Seed Odoo App Passwords from HR CSV (per-employee passwords).")
    ap.add_argument("--file", default=os.environ.get("TEST_USER_FILE", r"C:\Users\Dinesh\Downloads\app password employee"),
                    help="CSV path (default: %%TEST_USER_FILE%% or the Downloads file)")
    ap.add_argument("--dry-run", action="store_true", help="validate file only, no Odoo connection")
    ap.add_argument("--url", default=os.environ.get("ODOO_BASE_URL", "http://localhost:8023"))
    ap.add_argument("--db", default=os.environ.get("ODOO_DB", ""), help="Odoo database name (required for real run)")
    ap.add_argument("--create", action="store_true", help="create employee in Odoo if code not found")
    ap.add_argument("--limit", type=int, default=0, help="process only first N rows (pilot subset)")
    ap.add_argument("--verify-first", type=int, default=0, help="also test real API login for first N processed")
    ap.add_argument("--report", default="", help="write row-wise CSV report (no passwords)")
    args = ap.parse_args()

    records, errors = load_rows(args.file)
    summarize(records, errors)
    if args.limit:
        records = records[: args.limit]
        print(f"limit applied: processing {len(records)} rows")

    report_rows = [{"employee_code": c, "line": ln, "action": "error", "ok": "no", "error": m}
                   for ln, c, m in errors]

    if args.dry_run or not args.db:
        print("DRY-RUN/validation only — no Odoo connection made. "
              "Pass --db <DBNAME> (+$env:ODOO_ADMIN_PASSWORD or prompt) for a real run.")
        return 0

    login = os.environ.get("ODOO_ADMIN_LOGIN", "admin")
    password = os.environ.get("ODOO_ADMIN_PASSWORD") or getpass.getpass(f"Odoo admin password for '{login}': ")
    client = OdooClient(args.url, args.db, login, password)
    print(f"Connected to Odoo as uid={client.uid} db={args.db} url={args.url}")

    ok = fail = 0
    verified = 0
    for i, rec in enumerate(records):
        try:
            rec_id, action = client.apply_password(rec, args.create)
            if rec_id is None:
                raise RuntimeError(action)
            is_set = client.password_set(rec_id)
            login_ok = None
            if args.verify_first and verified < args.verify_first:
                login_ok = client.verify_login(rec["code"], rec["password"])
                if login_ok:
                    verified += 1
            ok += 1
            report_rows.append({"employee_code": rec["code"], "line": rec["_line"], "action": action,
                                "ok": "yes" if is_set else "no",
                                "error": f"app_password_set={is_set} login_ok={login_ok}"})
        except Exception as exc:  # per-row failure must not abort the batch
            fail += 1
            report_rows.append({"employee_code": rec["code"], "line": rec["_line"], "action": "error",
                                "ok": "no", "error": str(exc)[:300]})
        if (i + 1) % 50 == 0:
            print(f"  progress: {i + 1}/{len(records)} ok={ok} fail={fail}")

    print(f"DONE ok={ok} fail={fail} total={len(records)}")
    if args.verify_first:
        print(f"real API login verified: {verified}/{args.verify_first}")
    if args.report:
        with open(args.report, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=["employee_code", "line", "action", "ok", "error"])
            writer.writeheader()
            writer.writerows(report_rows)
        print(f"report written: {args.report} (contains NO passwords)")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
