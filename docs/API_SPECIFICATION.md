# Odoo HRMS REST API Specification (for Performance Platform)

Base URL: `ODOO_BASE_URL` (local `http://localhost:8023`, later odoo.sh — config only).
Auth: `Authorization: Bearer <token>` (from login; 7-day expiry; **one token per employee** —
a new login invalidates the previous token). All responses are flat:
`{"status": "ok"|"error", ...}` or `{"status":"error","message":"..."}` on failure.
Employee identity always comes from the token — never from client-supplied ids.

## Auth
| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/api/v1/hrms/auth/login` | `{"employee_code","password"}` | `{status, token, expires_at, employee}` / 401 |
| GET | `/api/v1/hrms/auth/me` | — (Bearer) | `{status, employee}` |
| POST | `/api/v1/hrms/auth/logout` | — (Bearer) | `{status, message}` |

## Employee / Attendance
| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/hrms/profile` | Full profile of token employee |
| GET | `/api/v1/hrms/attendance?month=&year=` | Own monthly records + late summary |
| POST | `/api/v1/hrms/attendance/punch` | Toggle check-in/out (daily singleton) |

## Leave
| Method | Path | Body / Notes |
|---|---|---|
| GET | `/api/v1/hrms/leaves/balance` | `[{leave_type_id, leave_type, allocated, used, balance}]` |
| GET | `/api/v1/hrms/leaves/types` | **NEW (Stage 4)** `[{id, name}]` dropdown source |
| GET | `/api/v1/hrms/leaves` | Own latest 50 |
| POST | `/api/v1/hrms/leaves/apply` | `{"leave_type_id","date_from","date_to","reason"}` → `{id, state}` |

## Permission / OD
| Method | Path | Body |
|---|---|---|
| GET | `/api/v1/hrms/permissions` | Own latest 50 |
| POST | `/api/v1/hrms/permissions/apply` | `{"date","start_time":float,"expected_return":float,"reason"}` (10:30 = 10.5) → create+submit |
| GET | `/api/v1/hrms/onduty` | Own latest 50 |
| POST | `/api/v1/hrms/onduty/apply` | `{"date","destination","purpose"}` → create+submit |

## Expense (NEW Stage 4 — `hrms_expense_api.py`, requires `hr_expense` installed)
| Method | Path | Body / Notes |
|---|---|---|
| GET | `/api/v1/hrms/expense-categories` | `[{id, name}]` products with `can_be_expensed=True` |
| POST | `/api/v1/hrms/expenses/apply` | `{"description","date","category_id","amount"}` → `{id, state, total}`; 400+message on error. Amount stored via `total_amount`; submit requires category; may auto-approve when employee has no manager |
| GET | `/api/v1/hrms/expenses` | Own latest 50 `{id, description, date, category, amount, state}` |

## Payroll
| Method | Path | Notes |
|---|---|---|
| GET | `/api/v1/hrms/payslips` | Own validated/done/paid (max 24) |
| GET | `/api/v1/hrms/payslips/<id>/pdf` | PDF binary; 404 unless slip belongs to token employee |

## Tasks / Grievance / Resignation / Policies / Notifications
| Method | Path | Body / Notes |
|---|---|---|
| GET | `/api/v1/hrms/tasks` | HR tasks assigned to token employee |
| PATCH/POST | `/api/v1/hrms/tasks/<id>` | `{"status","completion_remarks"}` (404 unless assigned) |
| GET | `/api/v1/hrms/grievances` | Own list |
| POST | `/api/v1/hrms/grievances/submit` | `{"category","description"}` |
| GET | `/api/v1/hrms/resignation` | Own list |
| POST | `/api/v1/hrms/resignation/submit` | `{"reason","resignation_date"?}` |
| GET | `/api/v1/hrms/policies` | Active policies + own ack state |
| POST | `/api/v1/hrms/policies/<id>/ack` | Acknowledge |
| GET | `/api/v1/hrms/notifications` | Latest 25 messages to token employee |

Total: 24 pre-existing routes + 4 Stage-4 routes = **28**. Platform registry seeds all 28
(`seed_hrms_apis`): the 4 new ones start inactive until the Odoo file is deployed.

---

## Platform Internal APIs (Django/DRF, APIView classes only)

Envelope: `{"success":bool,"message":"...","data":{},"errors":null}` · Pagination:
`?page=&page_size=` (max 200) inside `data` · Auth: Django session (CSRF for writes) ·
Authorization: `PlatformPermission` codenames per view (see `modules/accounts/permissions_catalog.py`).

| Area | Base path | Highlights |
|---|---|---|
| Health | `GET /api/health/` | deployment smoke (unauthenticated) |
| Accounts | `/api/accounts/me/`, `.../users/<id>/toggle-active/` | identity + effective permissions |
| Dashboard | `GET /api/dashboard/summary/` | real counts + 14-day execution trend |
| Environments | `/api/environments/` CRUD | registered Odoo targets |
| Connections | `/api/connections/` CRUD + `POST .../<id>/test-connection/` + `/configurations/` | 6-probe real-auth test (timeout vs auth distinguished) |
| Test users | `/api/test-users/` CRUD + `POST /import/` (multipart) | per-user encrypted credentials, masked reads |
| User groups | `/api/user-groups/` CRUD + `PUT .../<id>/members/` | env-consistent membership |
| API registry | `/api/api-registry/` CRUD + `toggle-active` + `discovery/scan|openapi` | drafts inactive until activated |
| API testing | `/api/api-tests/` CRUD + `POST .../<id>/run/`, `POST /run-bulk/` | approved cases only, redacted results |
| Scenarios | `/api/scenarios/` CRUD + `PUT .../<id>/steps/`, `POST .../<id>/duplicate/` | ordered steps, placeholders |
| Load testing | `/api/load-testing/` configurations CRUD | VU/spawn/duration/think-time/limits |
| Executions | `/api/executions/` create-from-config + `<id>/start|stop|logs` | lifecycle + production gate |
| Monitoring | `/api/monitoring/executions/<id>/live/` (5s-bucket series), `.../issues/`, `.../analyze/`, `/issues/` | measured-only charts data, bottleneck findings |
| Browser | `/api/browser-testing/` list + `POST /run/` | Playwright samples (timings, JS errors, screenshot) |
| Reports | `/api/reports/generate/`, list/detail, `.../<id>/download/` | PDF/XLSX/CSV incl. comparisons (no secrets in files) |

Manufacturing flows target Odoo web JSON endpoints via the web-session adapter
(e.g. `POST /web/dataset/call_kw/mrp.production/search_read`) — see the
"Manufacturing Daily Usage" preset steps; read-only by design.
Pilot findings (Stage 5): `POST /leaves/apply` can 400 with
"Expected singleton: res.users()" for some leave types and `GET /leaves` can 500
on the current Odoo build — reproduce with a single API test case before load.
