# Stage 1 — Architecture Document
## Odoo Performance Testing & Analysis Platform (Django)

> Status: **Stage 1 of 8** — design only, no application code yet (per §16 working agreement).
> Verified against the real codebase at `D:\kankriya_test\kankriya_hrms` (Odoo 19) on 09-Dec-2026.

---

## 0. Verified facts from the existing Odoo codebase (ground truth)

These were read directly from `kankriya_hrms` source — where they differ from the master prompt, **code wins**:

| # | Fact | Evidence |
|---|------|----------|
| F1 | **24 REST routes exist**, not 12: 3 auth (`login/me/logout`) + 21 in `hrms_rest_api.py` (`profile`, `leaves/balance`, `leaves`, `leaves/apply`, `permissions`, `permissions/apply`, `onduty`, `onduty/apply`, `attendance`, `attendance/punch`, `payslips`, `payslips/<id>/pdf`, `tasks`, `tasks/<id>`, `grievances`, `grievances/submit`, `resignation`, `resignation/submit`, `policies`, `policies/<id>/ack`, `notifications`) | `controllers/app_auth_api.py`, `controllers/hrms_rest_api.py` |
| F2 | Odoo-side response envelope is flat `{"status":"ok"\|"error", ...}` — **not** the platform's `{success,message,data,errors}`. Adapters must normalize. | `_json_response()` in `app_auth_api.py:6` |
| F3 | **One token per employee**: every login overwrites `app_api_token` (7-day expiry). A second login for the same employee instantly invalidates the first session. `verify_app_token` matches token + not expired + `app_access_enabled`. | `models/hr_employee_inherit.py:905-944` |
| F4 | Login requires `app_access_enabled=True` and a set App Password (`app_password_hash`); search accepts `employee_code` **or** `identification_id`. | `hr_employee_inherit.py:907-916` |
| F5 | ⚠️ **`hr_expense` is NOT in `__manifest__.depends`** (depends: base, mail, hr, hr_attendance, hr_holidays, l10n_in_hr_holidays, hr_payroll, l10n_in_hr_payroll, hr_recruitment, project). The new expense API (§11) only works if `hr_expense` is installed in the target DB. **Pilot gate G0 must verify this.** | `__manifest__.py:19-30` |
| F6 | Odoo 19 CE `hr.expense`: `action_submit()` exists; submit **requires `product_id`**; category domain is `product.product` with `can_be_expensed=True` (field lives on `product.template`); if the employee has **no manager/expense-manager, expenses auto-validate** (`_can_be_autovalidated`) → state becomes `approved`, not `submitted`. | `addons/hr_expense/models/hr_expense.py:97-104,1128-1148` |
| F7 | Seeded leave types: Earned Leave (EL), Floater, Marriage, LWP (`data/ir_leave_type_data.xml`). `GET /leaves/types` is a trivial `hr.leave.type` search. | module data file |
| F8 | Local environment today: Odoo on `http://localhost:8023` responds (HTTP 200 on `/web/login`), PostgreSQL 17 running, Python 3.12.10. **Redis and Locust are not installed on this Windows workstation.** | live checks, Stage 1 |
| F9 | Existing controllers share helpers `_json_response`, `_extract_bearer_token`, `_require_emp` — the new expense controller (§11) copies this pattern and imports from `app_auth_api`, exactly as `hrms_rest_api.py:7` does. | `hrms_rest_api.py:7-15` |

**Design consequences:** F2 → adapter normalization layer (§4). F3 → strict 1-VU-per-identity allocation with login-once lifecycle (§6). F5/F6 → pilot gates + expense-controller notes (§11 integration, Stage 4).

---

## 1. System overview

```
┌─────────────────────────────── Ubuntu server (no Docker) ───────────────────────────────┐
│                                                                                         │
│  Nginx (443, static, gzip) ──► Gunicorn (Django, 4w×8t) ──► PostgreSQL 17               │
│        ▲                          │   ▲                     Redis (broker/cache)        │
│        │                          │   │ Celery workers (ingestion, reports,                     │
│  Browser (Admin/Engineer/         │   │   connection tests, discovery, cleanup)               │
│   Report Viewer)                  │   │                                                         │
│                                   ▼   │                                                         │
│                         Runner Supervisor (Celery task, host process)                       │
│                                   │ subprocess argv list, shell=False                       │
│                                   ▼                                                         │
│                         Locust process(es) ──HTTP──► Odoo env (local :8023 ──► odoo.sh)   │
│                                   │ JSONL event stream + stats API (poll 5s)                │
│                                   ▼                                                         │
│                         Metrics ingestion (batched, time-bucketed) ──► PostgreSQL           │
│                                                                                         │
│  Playwright worker (Celery queue, max 5 browsers, separate venv/deps)                     │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

**Core separation (non-negotiable):** Django serves pages + its own API. Locust/Playwright run as **separate OS processes**, orchestrated via validated argv lists. Django request/response path never blocks on a test run; live data flows through batched metric ingestion.

---

## 2. Module breakdown

One deviation from §4, justified: a **`core`** app holds the shared kernel (response envelope, pagination, exception handler, encryption service, base models/mixins, audit mixin) so 20 feature modules don't each reinvent it. Everything else follows the prompt structure exactly.

| Module | Responsibility | Key models | Owns (APIView classes / pages) |
|---|---|---|---|
| `core` (shared kernel) | Envelope, pagination, exceptions, Fernet encryption, base class (`UUIDTimeStampedModel`, soft-delete), audit helper, permission mixins | — (base only) | — (used by all) |
| `accounts` | Platform users, Django auth, roles/permissions, password policy, activation, sessions | `ApplicationUser`, `Role`, `Permission` (+ M2M) | login/logout/forgot/reset pages; user/role admin APIs |
| `dashboard` | Landing aggregates, trends | — (read models/queries over executions+metrics) | dashboard page + chart-data APIs |
| `odoo_connections` | Environments + connection objects + auth adapters + connection testing | `OdooEnvironment`, `OdooConnection`, `AuthenticationConfiguration` | env CRUD, connection-test API (6 probes, §4) |
| `environments` | Environment lifecycle views/filters (kept separate per prompt; thin module over `odoo_connections` models is avoided — instead `environments` owns the `OdooEnvironment` model, `odoo_connections` owns `OdooConnection`+auth config) | see left | environment list/detail pages |
| `test_users` | TestUser master, import (Excel/CSV/manual/bulk), dedupe, seed command, CSV export for Odoo-side creation | `TestUser` | import wizard + row-error report API |
| `user_groups` | Named user sets (group = selection recipe, may combine in a test) | `TestUserGroup` (+M2M users) | group CRUD, member picker |
| `api_registry` | APIEndpoint master, discovery (source scan/OpenAPI/manual/import), seed `seed_hrms_apis` (all 24 verified routes, F1) | `APIEndpoint` | registry CRUD, discovery run API |
| `api_testing` | Single/bulk/sequential/concurrent API checks against approved test cases only | `APITestCase` | test-case APIs, "run" endpoints |
| `test_scenarios` | No-code scenario builder (ordered steps), 3 shipped presets (§12) | `TestScenario`, `ScenarioStep` | builder page/API |
| `manufacturing` | Manufacturing workflow definitions + scenario presets (read-mostly; explicit TEST-tag policy) | — (scenario/config extensions via `configuration`) | config pages |
| `hrms` | HRMS scenario presets + payload builders (leave/permission/OD/expense date logic per-VU) | — | config pages |
| `load_testing` | **Locust process management**, locustfiles, adapters-in-runner, stats polling, JSONL ingestion contract | `TestConfiguration`, `PerformanceMetric`, `UserExecutionResult`, `APIExecutionResult` | start/stop/status APIs |
| `browser_testing` | Playwright sample runs (≤5 browsers) | `BrowserTestResult` (ext. of execution results, stored in `TestExecutionLog`-adjacent table) | browser-run APIs |
| `test_execution` | Execution lifecycle state machine, live views, safe stop, allocation of identities | `TestExecution`, `TestExecutionLog`, `TestSchedule` | create/start/stop/live APIs |
| `monitoring` | Live aggregation queries, bottleneck rule engine outputs | `PerformanceIssue`, `SystemMetric` | chart-data APIs, issues API |
| `reports` | PDF/Excel/CSV generation, comparison reports | `TestReport` | generate/export APIs |
| `notifications` | In-app + (later) email notifications | `Notification` | list/mark-read APIs |
| `audit_logs` | Append-only audit trail (all mutations + test lifecycle events) | `AuditLog` | admin list/export API |
| `configuration` | Platform settings (limits, retention, production-write gate), health/version | `PlatformSetting` (typed key/value) | settings admin API |

Per-module file layout follows §4 exactly: `models.py, serializers.py, urls.py, admin.py, apps.py, filters.py, permissions.py, services/, api/views.py + api/urls.py, views/pages.py, tasks.py, selectors.py, tests/, migrations/`. Business logic lives in `services/`; APIViews stay thin (validate → service → envelope).

---

## 3. Data model (ERD)

UUID PKs + `created_at/updated_at` everywhere; soft-delete (`is_deleted, deleted_at`) on master data; indexes on `(execution, ts)`, `(execution, api)`, `(execution, user)` for metrics.

```mermaid
erDiagram
    Role ||--o{ ApplicationUser : grants
    Permission }o--o{ Role : grants
    ApplicationUser ||--o{ AuditLog : performs
    ApplicationUser ||--o{ Notification : receives

    OdooEnvironment ||--o{ OdooConnection : has
    OdooEnvironment ||--o{ AuthenticationConfiguration : has
    OdooEnvironment ||--o{ TestUser : scopes
    OdooEnvironment ||--o{ APIEndpoint : scopes
    OdooEnvironment ||--o{ TestExecution : targets

    TestUserGroup }o--o{ TestUser : contains
    TestUserGroup ||--o{ TestConfiguration : selected_by

    APIEndpoint ||--o{ APITestCase : tested_by
    APIEndpoint ||--o{ ScenarioStep : used_in
    TestScenario ||--o{ ScenarioStep : ordered_steps
    TestScenario ||--o{ TestConfiguration : drives

    TestConfiguration ||--o{ TestExecution : runs_as
    TestExecution ||--o{ TestExecutionLog : emits
    TestExecution ||--o{ PerformanceMetric : buckets
    TestExecution ||--o{ UserExecutionResult : summarizes
    TestExecution ||--o{ APIExecutionResult : summarizes
    TestExecution ||--o{ PerformanceIssue : findings
    TestExecution ||--o{ TestReport : exported_as
    TestExecution }o--o{ TestUserGroup : allocates
    TestSchedule }o--o{ TestConfiguration : triggers
```

**Model notes (decisions locked for Stage 2–3):**

- `TestUser.credential_encrypted` — Fernet ciphertext of the Odoo password/token secret; plaintext never stored, never logged, UI shows `••••••` + last-4 fingerprint only. Key from `ENCRYPTION_KEY` env (never in DB).
- `TestExecution` carries a **snapshot** of its config (env URL host, user count, scenario version, limits) so historical reports stay reproducible after masters change. No credentials in snapshot.
- `PerformanceMetric` = **time-bucketed aggregates** (5s buckets): `bucket_start, execution, api_endpoint(null=overall), module, requests, errors, timeouts, sum_ms, min_ms, max_ms, p50_ms…` Percentile *finals* per execution+API are computed exactly from the runner JSONL event stream by the aggregation worker and stored in `APIExecutionResult` — DB never stores raw per-request rows (retention: event files purged per `RAW_EVENT_RETENTION_DAYS`, default 7).
- `UserExecutionResult`: per-VU login outcome, request/error counts, first-failure timestamp — proves "every VU authenticated individually".
- Unique constraints: `(environment, employee_code)` on TestUser; `(execution, endpoint)` on APIExecutionResult; `(scenario, step_order)` on ScenarioStep; `(environment, name)` on APIEndpoint.

---

## 4. API architecture

### 4.1 Django platform API (internal)
- DRF **`APIView` classes only** (no ViewSets, no FBVs). Thin views → serializers → services → selectors.
- Uniform envelope: `{"success": bool, "message": str, "data": {}, "errors": null}`; errors: `{"field": ["msg"]}` or `{"detail": "..."}`. Centralized exception handler maps DRF/validation/`PermissionDenied`/service errors into the envelope with correct HTTP status — views never hand-build error bodies.
- Custom pagination: `?page&page_size` (max 200), response `{count, next, previous, results}` inside `data`.
- Lists everywhere: search + filterset + ordering (`filters.py` per module).
- Permission classes per APIView (`IsAuthenticated` + module permission codenames, e.g. `load_testing.can_start_execution`); Report Viewer role is read-only at API level, not just hidden menus.

### 4.2 Odoo-side adapters (the only place that knows Odoo's quirks)
Interface `OdooAuthAdapter` with `authenticate(identity) -> AuthSession`, `build_headers(session)`, `health_probes()`. Implementations:

| Adapter | Mechanism | Used for |
|---|---|---|
| `EmployeeTokenAdapter` | `POST /api/v1/hrms/auth/login` → per-user Bearer token (F3/F4) | HRMS virtual employees |
| `WebSessionAdapter` | `/web/login` CSRF+session cookie flow | Manufacturing/HR real Odoo users |
| `Json2Adapter` | Odoo 19 JSON-2 API key auth | Discovery/admin ops where available |
| `CustomApiAdapter` | Explicitly configured endpoint+credential mapping | Future custom APIs |

Adapters **normalize F2's flat `{status}` envelope** into `{ok, http_status, data, error_kind}` where `error_kind ∈ {auth, timeout, connect, http_4xx, http_5xx, parse, business}` — this taxonomy feeds monitoring (§12) and login-failure separation.

### 4.3 Connection test (6 probes, each distinctly reported)
1. URL reachable (TCP/HTTP, timeout-distinguished) → 2. login endpoint exists (method/status shape) → 3. **real authentication attempt** with a designated probe identity → 4. authenticated API call (`/auth/me` or `/web/dataset`) → 5. session/token captured (masked) → 6. latency recorded per probe. Result persisted on `OdooConnection` with `last_tested_at`, per-probe status/error_kind — never just "ping OK".

### 4.4 Safety invariants (enforced in services, tested in Stage 8)
- Only `active` APIEndpoints attached to an approved ScenarioStep/APITestCase may execute; discovery results are inert until promoted.
- Production-type environments: executions blocked unless `ALLOW_PRODUCTION_WRITES=true` **and** explicit per-run confirmation token; read-only scenarios get a separate, weaker gate. Defaults are deny.
- No shell strings anywhere: runner starts via argv-list `subprocess` (`shell=False`); all user input validated by serializers against allowlists (presets, ranges from `configuration` limits).

---

## 5. UI sitemap (all pages are Django TemplateViews; interactivity via fetch+CSRF to APIViews)

```
/login /logout /forgot-password /reset-password/<token>          (accounts)
/  (dashboard: stat cards, trend chart, concurrency chart, recent executions/failures/issues; env/project/module/date filters)
/environments/            /environments/<id>/        /environments/<id>/connection-test/
/connections/ (auth configs, adapters)
/test-users/  /test-users/new/  /test-users/import/  (+row-error report download)
/user-groups/  /user-groups/<id>/
/api-registry/  /api-registry/discovery/  /api-registry/test-cases/
/scenarios/  /scenarios/builder/<id>/   (visual step editor)
/hrms/config/  /manufacturing/config/
/executions/new/  /executions/<id>/live/  /executions/<id>/  /executions/ (history)
/executions/<id>/api-wise/  /executions/<id>/user-wise/  /executions/<id>/issues/
/reports/  /reports/compare/  /reports/<id>/download.pdf|xlsx|csv
/admin/users/ /admin/roles/ /admin/settings/ /admin/audit-logs/   (platform admin)
/notifications/
```

Shared partials (Stage 2): `sidebar, topbar, breadcrumb, page_header, stat_card, filter_bar, data_table, pagination, form_field, status_badge, confirm_modal, toast_container, chart_card, empty_state, skeleton`. Menu visibility driven by permissions; every button wired to a real APIView.

---

## 6. Load-runner design (Locust) — the heart of the platform

```
Django API ──► Celery task (orchestrator) ──► writes run-manifest.json (no secrets in argv!)
                                              │ allocates N distinct TestUsers (lease, Stage 5)
                                              ▼
                                   subprocess: [python, -m, locust, -f, hrms_pilot_locustfile.py,
                                                --headless, --users, N, --spawn-rate, R,
                                                --run-time, T, --host, <env host>, ...]
                                              │  credentials delivered via env/file (0600, deleted after)
              ┌───────────────────────────────┤
              ▼ poll /stats/requests every 5s ▼ JSONL events (per request, from runner hooks)
   MetricsIngestionWorker (Celery beat): JSONL tail ──► 5s buckets (PerformanceMetric)
                                        └─► on stop: exact percentiles ──► APIExecutionResult/UserExecutionResult
   Live API (spawn-count verification, RPS, errors, login success) ──► Chart.js polling (3s)
```

**Identity & token lifecycle (from F3 — this is where naive designs fail):**
- Allocation: execution leases `min(configured_users, group size)` **distinct** TestUsers; hard pre-flight failure if group < requested users (never reuse an identity twice in one run).
- Each `HttpUser.on_start`: authenticate **once** via adapter (token/cookies in-memory on that VU instance only); record login success/failure per user.
- Mid-run: **no re-login of the same identity** except single retry-once after a *connection* error that never reached Odoo (a 401 mid-run is recorded as failure, not silently re-authed — re-login would kill the... same VU's token is its own, but re-auth storms would distort auth metrics; rule: at most 1 re-auth per VU per run, counted separately).
- `on_stop`: best-effort logout (clears token server-side), failures ignored-and-logged.
- **Spawn verification**: runner summary `users_spawned` + per-user login records must equal configured count; discrepancy → execution flagged `completed_with_warnings` with explicit `expected vs spawned vs authenticated` numbers (acceptance criterion).

**Scaling guardrails:** one Locust process per execution, host-level concurrency cap (`MAX_CONCURRENT_EXECUTIONS`), runner is CPU-bound — pilot measures runner CPU so Stage 5 can state "≤X VUs per runner core"; horizontal path = multiple runner hosts later (manifest is host-agnostic), explicitly out of Stage 5 scope.

**Stop protocol:** SIGTERM → Locust writes final stats/JSONL → supervisor waits ≤30s → SIGKILL fallback → ingestion finalizes → execution `completed|failed` + issues engine runs.

---

## 7. Environments & secrets

- `.env` contract (full file ships with Stage 1, see `.env.example`): `ODOO_BASE_URL` (default `http://localhost:8023`), `ENCRYPTION_KEY`, DB/Redis, limits (`MAX_TEST_USERS=500`, `MAX_DURATION_SECONDS=1800`, `ALLOW_PRODUCTION_WRITES=false`, `PLAYWRIGHT_MAX_BROWSERS=5`, retention days). Switching local→odoo.sh = edit `ODOO_BASE_URL` + register env in UI. Zero code change.
- Fernet key generated once (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`), stored only in `.env`/server secret store. **Key rotation invalidates stored credentials** → re-import path documented; Stage 3 stores key-version prefix with ciphertexts to support future rotation.

## 8. Risks carried into pilot (see 02_PILOT_PLAN.md for gates)

1. `hr_expense` possibly not installed (F5) — blocks expense step only, not pilot start.
2. `action_submit` permission check runs as `env.user` — expense controller must create+submit under `sudo()` and pilot must confirm state (`submitted` vs auto-`approved`, F6) with a manager-less test employee.
3. Runner-host CPU saturation masquerading as Odoo slowness — pilot records runner CPU alongside results; conclusions invalid if runner >85% sustained.
4. Odoo 19 dev-mode/workers on local box unknown — pilot G0 records Odoo config (`workers`, `limit_time_cpu`) since it caps achievable concurrency regardless of platform quality.

## 9. Stage map (per §16, no whole-platform dump)

Stage 2 foundation → Stage 3 envs/users/groups (+seed) → Stage 4 registry/scenarios **+ Odoo expense API file (§11)** → Stage 5 Locust HRMS pilot → Stage 6 Playwright+issues → Stage 7 reports → Stage 8 tests + Ubuntu guide + README + `API_SPECIFICATION.md`.

---

## 10. Stage-1 decision log (user confirmations, 09-Dec-2026)

| # | Decision | Consequence for design |
|---|----------|------------------------|
| D1 | `hr_expense` **is installed** in the local DB (user-confirmed). F5 risk retired for local; G0 still records module-state evidence, and odoo.sh install state must be re-verified at switch time. | Expense API (§11) unblocked locally. |
| D2 | The 300 test employees **already exist in Odoo**: codes `ANM001..ANM300`, Odoo record IDs 29–328, status `created` (verified from the HR file by structure only — no password values read into docs/chat). Each employee has a **different** 12-char App Password. No shared test password. | `TestUser` stores a **per-employee encrypted credential** (already the design). The HR CSV header (`Employee Name,Email,Phone Number,Employee ID,App Password,Odoo ID,Status`) becomes the canonical import format for Stage 3. Affected superseded idea: `seed_test_users` fallback generator (`EMP-9001..` + shared password) is now only a fallback when no HR file exists. |
| D3 | Seed deliverable created early at user request: **`scripts/seed_odoo_app_passwords.py`** (stdlib only; `--dry-run` validated 300/300 rows) — looks up by `employee_code` first (odoo.sh-safe), falls back to file Odoo ID, sets `app_access_enabled` + `app_password`, verifies `app_password_set`, optional real-login check; passwords never printed/stored in code/report. | Run by useradmin on the Odoo host before pilot G1. Pilot identities are ANM001..ANM300. |
| D4 | Expense approvals are **manual by the user as manager inside Odoo** — platform creates+submits only. | Pilot G1 expectation: `submitted` if a manager/expense-manager is set on the employee, else auto-`approved` (F6) — recorded as observed state, not a failure either way. |
| D5 | **Pilot goal re-framed by user:** "300 employees using Odoo at the same time — speed/accuracy?" Manufacturing login-account provisioning is explicitly *not* the user's concern for now. | Stage 5 pilot = 300-simultaneous-employee HRMS load on local Odoo. Manufacturing adapters/workflows remain designed (§4.2/§9) but are not pilot-blocking. |
| D6 | All Odoo connection settings live in **one dedicated folder: `odoo_connection/`** (`settings.py` reads env only; no secrets inside), so the user can switch local→odoo.sh later by editing `.env` there/only there. | Django settings and all runner code import `odoo_connection.get_odoo_settings()`; grep-able single source of truth. Per-environment DB records (Stage 3) override these bootstrap defaults. |
| D7 | **Local Windows dev uses Celery eager mode** (`CELERY_TASK_ALWAYS_EAGER`, user-chosen at Stage-1 close): no Redis on Windows; jobs run synchronously in dev. Ubuntu production (Stage 8) uses real Redis broker. | Stage 2 ships an env toggle `CELERY_TASK_ALWAYS_EAGER=true` for local dev; same code path, prod sets it false. |

Open items carried forward: Q8 server specs (Stage 8), Q9 safety ceilings default 500 VU / 30 min / 2 concurrent (confirm or adjust), Q10 SMTP (console backend until real SMTP details exist).
