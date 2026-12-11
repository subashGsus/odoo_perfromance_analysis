#!/usr/bin/env python3
"""Live Stage-6 smoke (Django shell context via manage.py shell):
  python manage.py shell < scripts/smoke_stage6_live.py
1) Runs bottleneck analysis on the latest execution (Stage-5 pilot) and prints issues.
2) Runs a REAL Chromium page-load sample against Local Odoo /web/login (load-only,
   no credentials) and prints timings/JS errors/screenshot path.
"""
from django.contrib.auth import get_user_model

from modules.browser_testing.services.runner import run_browser_test
from modules.environments.models import OdooEnvironment
from modules.monitoring.services.issues import analyze_execution
from modules.test_execution.models import TestExecution

admin = get_user_model().objects.filter(username="admin").first()
execution = TestExecution.objects.order_by("-created_at").first()
print(f"execution: {execution.pk} status={execution.status} requests={execution.total_requests} errors={execution.total_errors}")
created = analyze_execution(execution)
print(f"analysis created/updated issues: {len(created)}")
for issue in execution.issues.order_by("-created_at"):
    print(f"  [{issue.severity}] {issue.rule} :: {issue.title} :: evidence={issue.evidence}")

env = OdooEnvironment.objects.get(name="Local Odoo")
print(f"browser run vs {env.base_url}/web/login (chromium, load-only)...")
row = run_browser_test(admin, env, browser_name="chromium", headless=True,
                       navigate_paths=["/web"], login_path="/web/login")
print(f"BROWSER status={row.status} http={row.http_status} title={row.page_title!r}")
print(f"  navigation_ms={row.navigation_ms} dcl_ms={row.dom_content_loaded_ms} lcp_ms={row.lcp_ms} duration_ms={row.duration_ms}")
print(f"  js_exceptions={row.js_exceptions} failed_requests={row.failed_requests[:3]} console_errors={row.console_errors[:3]}")
print(f"  screenshot={row.screenshot_path or '(none)'} error={row.error_message or '-'}")
print("SMOKE6 DONE")
