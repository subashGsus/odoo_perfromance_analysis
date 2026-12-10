# Stage 1 — Pilot Plan: HRMS Local Pilot (executes in Stage 5)

Goal: prove, on **local Odoo (`http://localhost:8023`)**, that N distinct virtual employees can authenticate individually and run the HRMS apply-flow while the platform measures per-request latency, errors, and login outcomes correctly. Manufacturing pilot follows the same gates with read-only flows (Stage 5b).

## Scope (in)
- HRMS EmployeeTokenAdapter flow: login → leave balance → attendance → leave apply → permission apply → OD apply → expense apply (Stage 4 endpoint) → status lists → payslips list → logout.
- VU counts: 1 (smoke) → 20 → 50 → 100 → **200 (pilot target)**. 300/500 only after 200 passes cleanly.
- Negative security case: VU-A's token must fail on VU-B's payslip PDF / data (existing controller already scopes by token employee — pilot proves it under load).

## Scope (out)
- Real employee accounts, production Odoo, Manufacturing writes, HR approvals (creates land in draft/submitted states; approval flow is Odoo UI, not API-tested).
- Any claim about Odoo.sh internals (CPU/DB) — only client-measured timings (prompt §12 rule).

## Gates (each must pass before the next)

### G0 — Environment truth (½ day, blocks everything)
Run in Odoo shell / UI on the local DB and record answers in the execution report:
1. `hr_expense` installed? (`env['ir.module.module'].search([('name','=','hr_expense')]).state`) — F5. **User-confirmed installed in the local DB (09-Dec-2026)**; G0 records the module state as evidence anyway. Expense step stays disabled until Stage 4 ships the controller.
2. Count `product.product` with `can_be_expensed=True` (need ≥1; create TEST-tagged category if 0).
3. Odoo server config: `workers`, `limit_time_cpu/real`, dev-mode on/off. (Dev-mode longpoll/thread limits will cap concurrency — expected, recorded not "fixed" silently.)
4. 3 manual curls: wrong password → 401 envelope; correct login → token; replay token on `/leaves/balance` → 200. Confirms F2/F3/F4 behavior live.
5. Runner host baseline: CPU cores/RAM; Locust installed in platform venv.

### G1 — Single-user smoke (1 VU, then manual API test cases)
- Every §9 employee flow passes once via `api_testing` single-run (validates registry payloads before any load).
- Expense apply visible in Odoo UI (Expenses app) with state recorded (`submitted` expected **only if** employee has manager/expense-manager; else `approved` per F6 — either is a *pass* if documented, a *fail* if unexpected).

### G2 — 20 VU / 5 min
Pass criteria: spawned == authenticated == 20; error rate < 1% (excl. deliberate negative case); login success reported separately; per-API P95 captured; runner CPU < 85%.

### G3 — 50 → 100 VU / 5 min each
Pass: same criteria; spawn verification holds at each step; comparison report 20v50v100 generates with % deltas; safe-stop exercised once mid-run (results persist, state = `cancelled`/`completed` correctly).

### G4 — 200 VU pilot / 10 min (acceptance run)
Flow weights: login once/VU, then weighted tasks (balance/attendance/status reads 60%, leave/permission/OD/expense applies 40%), think time 1–3s, timeout 10s, spawn 10/s.
Pass: all G2 criteria + PDF & Excel reports generate from this run; bottleneck engine emits ≥ the known injected findings (e.g., if P95 on any endpoint > threshold, an issue row exists with evidence); historical comparison 50v200 correct.

## Test-data rules
- Identities: **`ANM001..ANM300`** — already created in local Odoo (record IDs 29–328 per HR file), **each with its own different App Password** (no shared password; D2/D3 in architecture doc). Before G1, run `scripts/seed_odoo_app_passwords.py` (dry-run validated) so `app_access_enabled=True` + App Password hash are set on every record; platform Stage-3 import then stores each credential Fernet-encrypted per TestUser. 300-simultaneous is the pilot's headline question (D5).
- Payloads carry reason prefix `LOADTEST-<run_id>-<vu>` so every created leave/permission/OD/expense is findable in Odoo in one search. Cleanup = Odoo-side delete/cancel by that prefix on the test DB; platform never deletes Odoo records (except the future TEST-tagged Manufacturing cleanup strategy, Stage 5b).
- Dates: applies use future dates spread over the next 60 days per VU (avoids same-day overlap false failures); attendance punch excluded from pilot load (creates singleton daily state per employee — tested in G1 only).

## Abort criteria (any ⇒ stop run, mark failed-with-reason)
- Error rate > 10% over any rolling 60s, or login success < 90%, or spawned ≠ authenticated after ramp completes, or runner CPU > 95% sustained 60s (results invalid, not "Odoo is slow").

## Deliverables at pilot end
Run report (config snapshot, G0 answers, per-API/user percentiles, spawn verification, issues list), updated `API_SPECIFICATION.md` (expense + leaves/types), go/no-go note for odoo.sh timing (window, expected headroom ≥ 3× the 200-VU local P95 before touching shared infra).
