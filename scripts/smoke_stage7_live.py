#!/usr/bin/env python3
"""Live Stage-7 smoke (run via: python manage.py shell -c "exec(open('scripts/smoke_stage7_live.py').read())")
Generates XLSX/PDF/CSV for the latest execution + a comparison of the two latest
executions, verifies files exist and contain no known test-user password.
"""
import csv
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model

from modules.reports.services.generator import generate_report
from modules.test_execution.models import TestExecution

admin = get_user_model().objects.filter(username="admin").first()
executions = list(TestExecution.objects.order_by("-created_at")[:2])
latest = executions[0]
print(f"latest execution: {latest.pk} planned={latest.planned_users} status={latest.status}")

secret = ""
hr_file = Path(r"C:\Users\Dinesh\Downloads\app password employee")
if hr_file.exists():
    for row in csv.DictReader(hr_file.read_text(encoding="utf-8-sig").splitlines()):
        if row["Employee ID"].strip() == "ANM001":
            secret = row["App Password"]
            break

for fmt in ("xlsx", "pdf", "csv"):
    report = generate_report(admin, execution=latest, report_type="execution_summary", format=fmt)
    path = Path(settings.MEDIA_ROOT) / report.file_path
    raw = path.read_bytes() if path.exists() else b""
    leak = bool(secret) and secret.encode() in raw
    print(f"[{report.status}] {fmt}: {report.file_path} bytes={len(raw)} secret_leak={leak}")

if len(executions) >= 2:
    ordered = list(reversed(executions))  # baseline first
    report = generate_report(admin, execution_ids=[str(e.pk) for e in ordered],
                             report_type="comparison", format="xlsx")
    path = Path(settings.MEDIA_ROOT) / report.file_path
    raw = path.read_bytes() if path.exists() else b""
    print(f"[{report.status}] comparison xlsx: {report.file_path} bytes={len(raw)} "
          f"secret_leak={bool(secret) and secret.encode() in raw}")
print("SMOKE7 DONE")
