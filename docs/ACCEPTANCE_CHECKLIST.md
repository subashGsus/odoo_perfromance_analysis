# Acceptance Checklist (§17) — evidence at Stage 8 close

Status key: ✅ verified · 🟡 implemented, live verification pending listed item · ⛔ blocked by external (Odoo-side) item

| # | Criterion | Status | Evidence |
|---|-----------|--------|----------|
| 1 | Multiple environments (local + odoo.sh); connection test proves **real authentication** | 🟡 | Local env + 6-probe test **live-passed** (ANM001 real login, token accepted by `/auth/me`). Second env registration is UI/API-proven by tests; odoo.sh live check pending your odoo.sh URL deploy. |
| 2 | 300 test users; groups; 20/50/100/200/500 VU configs w/o code change | 🟡 | 300 imported live (ANM001–300), group "HRMS All 300". Allocation tested at 300 distinct; 500-pool rejection tested. **Live runs executed: 5 VU & 20 VU.** 50/100/200 live ramp pending Odoo bug fixes below. |
| 3 | Every VU authenticates individually; spawned == configured verified | ✅ | Live pilot: planned 20 = spawned 20 = authenticated 20, login failures reported separately; mismatch → `completed_with_warnings`. |
| 4 | HRMS workflows end-to-end on local Odoo; expense visible after submit; security negative test | ⛔ | Login/balance/permission/OD/payslip-list/logout live-verified. **Expense + 2 leave defects blocked on your Odoo side**: expense file deploy pending (commands in `odoo_side/README_DEPLOY.md`); `leaves/apply` 400 "Expected singleton: res.users()" and `GET /leaves` 500 reproduced at 1 VU — these are in `kankriya_hrms`, fix there, then re-run pilot. Negative case (payslip PDF of another employee → 404) is controller-enforced; add to pilot run after fixes. |
| 5 | Manufacturing read workflows; no real production records touched | 🟡 | Preset + web-session adapter + custom dataset steps implemented & unit-tested (mock). Live run needs a real Odoo **web** test user (your side to provide) — by design never planned in pilot scope (D5). |
| 6 | Per-request response times; P50/P90/P95/P99; login failures separate; user/API/module analysis | ✅ | Ingestion percentile unit-exact; live API-wise/user-wise/module-wise results pages verified. |
| 7 | Live charts update during run; safe stop; results persist | ✅ | Live monitor polled during pilot; **live stop smoke**: cancelled mid-run with 100 requests finalized & kept. |
| 8 | Historical comparison with % deltas; PDF + Excel reports | ✅ | Comparison XLSX generated live; delta math unit-exact (5%→10% = +100%). |
| 9 | Playwright validates one real browser workflow with JS-error detection | ✅ | Live Chromium vs `/web/login`: passed, nav/DCL/LCP measured, 0 JS errors, screenshot. Web-login-attempt variant pending a web identity (same item as #5). |
| 10 | All screens functional (zero dummy UI); all APIs APIView classes | ✅ | Grep-verified: no ViewSet/ModelViewSet/api_view anywhere in modules; every sidebar link is a working page (stubs for later stages were never linked). |
| 11 | Ubuntu w/o Docker per guide; `ODOO_BASE_URL` switch = no code change | 🟡 | `docs/DEPLOYMENT_UBUNTU.md` complete (systemd ×3, Nginx, PG/Redis/Celery/backup). Actual Ubuntu install not executed from this Windows workstation — follow guide on the server; switch procedure documented in §9 of the guide. |

**Bottom line:** platform code, tests (96 passing), live local pilot, browser sample, bottleneck
analysis and reports are complete. Remaining items are external actions: (1) deploy the Odoo
expense file + fix the two leave defects in `kankriya_hrms`, (2) provide a web-session test
user for Manufacturing/browser-login live runs, (3) run the 50→100→200 VU ramp, (4) install on
the Ubuntu server per guide, (5) odoo.sh switch when ready.
