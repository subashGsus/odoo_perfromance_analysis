# Odoo Performance Testing & Analysis Platform

Django platform used **only by the performance testing team/admin** to answer:
*"How many simultaneous users can our Odoo 19 (HRMS + Manufacturing) handle,
which APIs slow down, and where are the bottlenecks?"*

Virtual users (Locust) authenticate individually — N VUs = N distinct test
identities, each with its own token/session (never a shared admin session).
Real employees never log in here. Local dev runs on Windows + PostgreSQL with
Celery eager mode (no Redis locally); production is Ubuntu + Redis, no Docker.

## Status: Stages 1–8 complete ✅ (96 tests passing)
Acceptance mapping with honest pending items: [`docs/ACCEPTANCE_CHECKLIST.md`](docs/ACCEPTANCE_CHECKLIST.md)

| Stage | Deliverable |
|---|---|
| 1 | Architecture + pilot plan (`docs/01_ARCHITECTURE.md`, `docs/02_PILOT_PLAN.md`) |
| 2 | Django foundation (settings split, PostgreSQL, auth/roles, base UI, audit) |
| 3 | Environments/connections + 4 auth adapters + real-auth connection test · Test Users import (ANM001–300) · User Groups |
| 4 | API Registry (28 seeded) + discovery · API Testing · Scenario builder + 3 presets · **Odoo expense API** (`odoo_side/`) |
| 5 | Locust runtime + supervisor + ingestion (P50–P99) · executions, live monitor, results · live 20-VU pilot |
| 6 | Playwright browser samples · bottleneck analysis (evidence vs hypothesis) |
| 7 | Reports PDF/Excel/CSV + comparisons with % deltas |
| 8 | Full test suite · Ubuntu deployment guide (`docs/DEPLOYMENT_UBUNTU.md`) · this README |

## Quickstart (local Windows dev)
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m playwright install chromium     # browser samples (once)
copy .env.example .env                                     # fill secrets (never commit .env)
# generate keys:
.\.venv\Scripts\python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"  # ENCRYPTION_KEY
.\.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(50))"                               # DJANGO_SECRET_KEY
# PostgreSQL: create role perf_platform + database odoo_perf_platform (see DEPLOYMENT_UBUNTU.md §2)
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py seed_roles
.\.venv\Scripts\python manage.py createsuperuser
.\.venv\Scripts\python manage.py runserver 0.0.0.0:8000
```
Open http://localhost:8000 · health check `GET /api/health/`.

First data (local pilot path):
```powershell
.\.venv\Scripts\python manage.py seed_test_users --file "C:\Users\Dinesh\Downloads\app password employee"  # ANM001..300
.\.venv\Scripts\python manage.py seed_hrms_apis
.\.venv\Scripts\python manage.py seed_scenarios
```
(For Odoo-side creation of the employees with App Passwords see
`scripts/seed_odoo_app_passwords.py` — only needed if passwords aren't set in Odoo yet.)
Then in the UI: Environments → connection for Local Odoo → **Run Connection Test** →
User Groups (e.g. HRMS All 300) → Create Test (HRMS Apply Flow, 20 VU) → Start → Live Monitor.

## Key commands
```powershell
.\.venv\Scripts\python manage.py test                 # Django tests
.\.venv\Scripts\python -m pytest -q                   # same suite via pytest (96 tests)
.\.venv\Scripts\python scripts\smoke_stage3_live.py   # env/connection/300-users live smoke (needs server)
.\.venv\Scripts\python scripts\smoke_stage4_live.py   # registry + live API test
.\.venv\Scripts\python scripts\smoke_stage5_live.py   # Locust pilot (env VU_COUNT/DURATION/SCENARIO_NAME)
.\.venv\Scripts\python scripts\smoke_stage8_stop_live.py  # safe-stop proof
.\.venv\Scripts\python manage.py purge_old_runs       # retention cleanup of raw Locust events
```
Stage-6 smoke runs inside the shell: `manage.py shell -c "exec(open('scripts/smoke_stage6_live.py').read())"` (same pattern for stage 7).

## Production (Ubuntu)
See [`docs/DEPLOYMENT_UBUNTU.md`](docs/DEPLOYMENT_UBUNTU.md): PostgreSQL, Redis, Celery
worker+beat, Gunicorn (`--workers 4 --threads 8`), Nginx, systemd units, backups, and the
odoo.sh switch (change `ODOO_BASE_URL` in `.env` only — connection defaults live in the
single dedicated `odoo_connection/` folder).

## Architecture in one screen
- **Modules** under `modules/`: core (envelope/pagination/exceptions/Fernet), accounts
  (platform users/roles/permissions), dashboard, environments, odoo_connections (adapters),
  test_users, user_groups, api_registry, api_testing, test_scenarios, hrms, manufacturing,
  load_testing (config/metrics/results + Locust supervisor/ingestion), browser_testing,
  test_execution (lifecycle/logs/schedules), monitoring (live series + bottleneck issues),
  reports, notifications (model/API in later polish), audit_logs, configuration.
- APIs: DRF **APIView classes only**, uniform `{success,message,data,errors}` envelope,
  custom pagination, service layer (no business logic in views), permission classes.
- Pages: Django TemplateViews + Bootstrap 5 + Chart.js + vanilla JS (fetch + CSRF).
- Odoo side: existing `kankriya_hrms` REST API (flat `{status}` envelope normalized by
  adapters) + Stage-4 expense controller in `odoo_side/` (deploy: `odoo_side/README_DEPLOY.md`).

## Known external items (not platform defects)
- Deploy `hrms_expense_api.py` to Odoo, then activate the 4 expense endpoints in API Registry.
- Odoo-side bugs found by the pilot (reproduce at 1 VU): `POST /leaves/apply` 400
  "Expected singleton: res.users()" for some leave types; `GET /leaves` returns 500.
- Live 50/100/200 VU ramp after those fixes; Manufacturing browser/web live runs need a
  real Odoo web test user.
- Docs: [`docs/01_ARCHITECTURE.md`](docs/01_ARCHITECTURE.md) ·
  [`docs/02_PILOT_PLAN.md`](docs/02_PILOT_PLAN.md) ·
  [`docs/API_SPECIFICATION.md`](docs/API_SPECIFICATION.md) ·
  [`docs/DEPLOYMENT_UBUNTU.md`](docs/DEPLOYMENT_UBUNTU.md) ·
  [`docs/ACCEPTANCE_CHECKLIST.md`](docs/ACCEPTANCE_CHECKLIST.md)
