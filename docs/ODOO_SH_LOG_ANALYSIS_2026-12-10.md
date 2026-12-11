# Odoo.sh Log Analysis Report — 2026-12-10

Source: odoo.sh `odoo.log` excerpt pasted by user (DB `kankriya-hrms-stage-43126459`, Odoo 19.0, single worker pid 4).
Log time = UTC. IST = UTC + 5:30 (07:35 UTC = 13:05 IST).
All API traffic in the excerpt comes from one IP: `42.104.122.193`. No other client IP touches the HRMS API.

---

## 1. Log line decoding (most important — verified from Odoo 19 source)

Example line:

```
2026-12-10 07:50:41,215 4 INFO kankriya-hrms-stage-43126459 werkzeug: 42.104.122.193 - - [10/Dec/2026 07:50:41] POST /api/v1/hrms/auth/login HTTP/1.0 200 - 85 0.023 0.153
```

Odoo 19 `odoo/netsvc.py` → `PerfFilter.format_perf(query_count, query_time, remaining_time)` appends three numbers to every werkzeug line:

| Trailing token(s) | Meaning |
|---|---|
| `200` | HTTP status code |
| `-` | separator in werkzeug message |
| `85` | **SQL query count** for this request (NOT response size) |
| `0.023` | **DB time** in seconds (sum of SQL execution) |
| `0.153` | **Remaining time** in seconds = total − DB time (Python code, password hashing, waiting/locks) |

Total server time ≈ DB time + remaining time. This is the correct reading — earlier confusion ("84 bytes response") is wrong; 84/85 is the query count.

---

## 2. Timeline (what happened, in order)

| UTC | IST | Event |
|---|---|---|
| 07:35:56 – 07:36:04 | 13:05 | **Phase A:** login/me loop from test app (excerpt starts mid-stream; real start earlier, unknown) |
| 07:36:04 – 07:37:18 | — | 74 s silence — no API hit (client paused / switched scenario) |
| 07:37:18 – 07:38:18+ | 13:07 | **Logout flood:** only `/auth/logout`, ~5 req/s for ≥60 s |
| 07:39:14 | 13:09 | Biometric cron runs → ERROR (Node API down, see §6) |
| 07:40:20 | 13:10 | Server shutdown initiated (graceful SIGINT, 6 DB connections closed) |
| 07:40:20 – 07:50:33 | 13:10–13:20 | ~10 min gap: instance stopped / build+deploy (no odoo log lines) |
| 07:50:33 | 13:20 | Odoo 19.0 process starts |
| 07:50:35 | 13:20 | HTTP service up via socket activation (**before** registry ready — requests queue here) |
| 07:50:35–39 | | 325 modules load (3.81 s), registry loaded 07:50:40.054 (4.552 s), routing map 07:50:40.087 |
| 07:50:40.949 | 13:20 | First 4 queued logins complete (sizes/queries 121–129, total ~5 s each — cold start) |
| 07:50:41 – 07:52:40 | 13:20–13:22 | **Phase B:** login/me loop resumes, ~5 req/s for ~2 min |
| 07:51:40 | | Biometric cron ERROR again |
| 07:53:29 | 13:23 | Real browser activity: User 2 device log insert, `/websocket/*` calls (user opened Odoo web UI — probably to check these logs) |

Estimated request volumes (duration × observed ~5 req/s pacing ×≈; excerpt is not a complete file, so these are estimates, not exact counts):

- Phase A login/me: ~8 s visible ≈ 40 requests (run actually started before excerpt)
- Logout flood: ≥60 s ≈ **~300 logout requests**
- Phase B login/me: ~119 s ≈ **~600 requests** (~300 login + ~300 me, alternating blocks of ~10)
- Total API requests in excerpt: roughly **950**

HTTP status: **every single HRMS API call in the excerpt is `200`**. Zero 401 / 404 / 500. Log does not contain response bodies, so business-level success (token issued vs error envelope) cannot be read directly from the log — see §8.

---

## 3. App hit pannum pothu Odoo side-la enna nadakkuthu

### POST /api/v1/hrms/auth/login (controller `app_auth_api.py:35`)
1. HTTP request lands on threaded werkzeug handler (HTTP/1.0 → new TCP connection per request, no keep-alive).
2. `ir.http` routing match → `api_app_login` controller (`auth='none'` route).
3. `request.env['hr.employee'].sudo().authenticate_app_user(employee_code, password)` (`hr_employee_inherit.py:940`).
4. Password verification (hash compare — Python time, part of "remaining").
5. **On the success path it WRITES to the employee record** (`emp.sudo().write({...})` at line 940, presumably token + expiry + last-login). Evidence: the 07:50:40.717 warning stack trace goes exactly through this write.
6. That write cascades through many overrides (from the same stack trace):
   `hr_skills.hr_employee.write` → `hr_holidays` → `hr_attendance` → `hr.models.hr_employee.write` → `mail_thread.write` → `mail_activity_mixin.write` → **`kankriya_audit_log.auditlog_rule.write_full`** → `ai_fields.models.write` → `odoo.orm.models.write`, then DB commit.
7. JSON response `{status, token, expires_at, employee}` returned, werkzeug logs perf numbers.

Key point: **login is a WRITE operation, not a read.** Every login runs the full employee-write pipeline including audit logging.

### GET /api/v1/hrms/auth/me
1. Controller extracts Bearer token, `verify_app_token(token)` — sudo search on `hr.employee` by token.
2. Read-only: ~5 SQL queries, returns employee JSON. No write cascade. This is why it is ~12× faster than login.

### POST /api/v1/hrms/auth/logout
1. Verify token (search), then **write clearing the token** — same hr.employee write cascade as login (hence ~83 queries, similar DB time to login, minus password-hash time).
2. Returns `{status:"ok", message:...}`.

---

## 4. Time analysis (server side, from perf numbers)

Steady-state (warm) values observed across hundreds of requests:

| Endpoint | Queries | DB time | Remaining (Python+wait) | Total ≈ DB+Remaining | Notes |
|---|---|---|---|---|---|
| POST `/auth/login` (before restart) | 84 | 19–29 ms | 132–174 ms | **~150–200 ms** (typ. ~170 ms) | query count 84 both phases |
| POST `/auth/login` (after restart) | 85 | 18–32 ms | 132–196 ms | **~150–220 ms** (typ. ~170 ms) | +1 query vs before restart (minor) |
| GET `/auth/me` | 5 | 3–4 ms | 10–16 ms | **~13–20 ms** (typ. ~14 ms) | occasionally 20–25 ms remaining under load |
| POST `/auth/logout` | 83 | 18–33 ms | 34–66 ms | **~55–95 ms** (typ. ~65 ms) | no password hash → remaining much lower than login |
| POST `/websocket/peek_notifications` | 3 | 2 ms | 5 ms | ~7 ms | browser bus polling, normal |
| POST `/websocket/on_closed` (first, new user IP) | 22 | 13 ms | 35 ms | ~48 ms | session/device cleanup on tab close |
| Biometric cron (failed) | — | — | — | 10–20 ms wall | fails fast, see §6 |

Cold-start first 4 logins after restart (07:50:40.949–957, all complete within 8 ms of each other):

| Queries | DB time | Remaining | Total ≈ |
|---|---|---|---|
| 121–129 | 253–497 ms | 4,950–5,200 ms | **~5.2–5.7 s** |

Interpretation:
- The ~5 s remaining is mostly **waiting**: requests were accepted at socket activation (07:50:35.5) but held until the registry finished loading (07:50:40.05). Processing itself (DB time 0.25–0.5 s during cold cache warmer) is only ~10% of that.
- Steady login DB time is tiny (~23 ms for 84 queries ≈ 0.27 ms/query — DB on LAN 192.168.1.1 is fast). **DB is not the bottleneck.**
- Remaining ~145 ms for login = password hash verification + Python ORM write cascade (8+ write overrides incl. audit log) + JSON/env setup. This is the optimization target (§7).
- `me` total ~14 ms is excellent — token search path is lean.
- Logout proves the point: same write cascade without password hashing → remaining drops from ~145 ms to ~42 ms. So roughly **~100 ms of login's remaining time is password hashing**, ~40 ms is write/ORM overhead.

Client-side vs server-side latency:
- In this Dec-10 run, requests from the test app arrive every ~200 ms (see §5). Login server time ~170 ms fits inside that 200 ms pacing — so end-to-end client latency for login in this run is ≈200 ms, of which Odoo server processing is ~170 ms. Network/TLS/client overhead is small (~30 ms) because the client is sequential and pacing-bound.
- For `/me`: server 14 ms, but spacing is still 200 ms → **~186 ms is client-side pacing (sleep/think-time), not server time.**
- Contrast with the Dec-9 Locust events in this workspace (`media/locust_runs/*/events.jsonl`): client-recorded latency for the same endpoints was ~2,000–2,500 ms. That run was concurrent (multiple VUs); the extra ~2 s is queueing (proxy/connection/TLS per-request setup in `hrms_token.py` — a fresh `httpx.Client` per call, HTTP/1.0, no keep-alive) — **not** Odoo processing, which this log proves is 14–170 ms. Lesson: client-perceived latency ≠ Odoo time; most of it is network/connection/queue overhead under concurrency.

---

## 5. Client behaviour analysis (test app side, from log patterns)

Observed from timestamps/IP/protocol — high confidence:

1. **Single source IP** `42.104.122.193` for all HRMS API calls (test app server/instance). Browser websocket calls at 07:53 come from 2–3 IPs (real users).
2. **HTTP/1.0** for every API call → client does not reuse connections (new TCP+TLS handshake per request). Browser uses HTTP/1.1.
3. **Pacing: exactly ~200 ms between requests** (5 req/s), across login, me and logout phases, regardless of endpoint server time (14 ms me vs 170 ms login both spaced 200 ms). This is a client-imposed timer/think-time (`sleep(0.2)`-style pacing), not server-bound.
4. **Mostly sequential** — completions rarely overlap (login total ~170 ms < 200 ms spacing). Occasional overlaps in Phase A and the 4 simultaneous completions after restart indicate a small number of concurrent workers/threads at times, but never a heavy parallel load. Odoo server utilization: login blocks ~85% of one thread, me blocks ~7%, logout blocks ~32%. **The Odoo server is not being load-tested in this excerpt — it is being politely pinged 5×/second by one sequential loop.**
5. **Pattern: blocks of ~10 logins → ~10 me → repeat** (Phase B, every ~4 s a full cycle). Consistent with "authenticate 10 test employees, then verify /me for each, then repeat the whole run". The loop repeats continuously for at least 2 minutes (Phase B) — if this was meant to be a one-shot test run, the repetition is a client loop/retry that never terminates (or a continuous load execution left running).
6. **Logout flood (07:37:18–07:38:18+):** ~300 sequential logouts with no logins interleaved, query count staying at 83 → each call finds a valid token and performs the full clear-token write. This is many distinct employees being logged out one after another (e.g., a bulk "logout all" console run executed sequentially), not one stuck retry of the same token (same-token retries would fail token verification early and show ~5 queries).

---

## 6. Non-API log events

### Biometric cron ERROR (×2 in excerpt)
```
Job 'Biometric: Sync MS SQL Punches' (82) starting
ERROR kankriya_biometric_sync: Failed to fetch punches from Node.js API:
HTTPConnectionPool(host='localhost', port=3000): Max retries exceeded with
url: /api/punches?last_slno=0 (Connection refused [Errno 111])
fully done (duration 0.01–0.02s)
```
- Odoo cron tries `http://localhost:3000/api/punches` — the Node.js biometric middleware is **not running inside the odoo.sh container** (odoo.sh only runs Odoo + Postgres; `localhost:3000` is empty there).
- It fails fast, syncs 0 punches, `last_slno` stays 0 forever. Harmless to Odoo uptime, but it means **no biometric punches are syncing on this stage instance**, and it will spam ERROR every cron interval.
- Fix: point the sync config to the real Node service URL (external host reachable from odoo.sh), or disable cron job 82 on stage.

### Shutdown / restart
- 07:40:20 graceful shutdown (SIGINT; "Hit CTRL-C again…", 6 connections closed, cron workers released at max-age 0).
- 07:50:33 restart: Odoo 19.0, config `/home/odoo/.config/odoo/odoo.conf`, DB `p_kankriya_hrms_stage_43126459@192.168.1.1:5432`, addons paths include `/home/odoo/src/user/*` custom modules, 325 modules, registry in 4.552 s. Startup is healthy.
- `Could not determine if database exists… permission denied for table pg_database` — standard odoo.sh restricted DB user, harmless.
- AutoReload watcher (inotify) watching all addon paths; HTTP via socket activation.

### Browser activity (07:53:29)
User 2 device-log insert + `/websocket/on_closed` (22 queries, new IP 157.51.28.89) and peek/on_closed from 42.104.122.193 — a human opened the Odoo web UI (13:23 IST) while API loop had stopped (~07:52:40). Normal bus/session traffic.

---

## 7. Warnings in log (all non-fatal; priority order)

| # | Warning | Where | Risk / fix |
|---|---|---|---|
| 1 | `hr.employee.primary_bank_account_id` should be searchable — for `emp_bank_holder_name`, `emp_bank_ifsc`, `emp_bank_account_number`, `emp_bank_name`, `emp_bank_branch` | Triggered on first login write (07:50:40 stack through `authenticate_app_user` → `write`) | Bank display fields on employee may not recompute correctly when `res.partner.bank` changes. Fix field definitions/depends in `kankriya_hrms` hr_employee bank computes. Reappears once per process restart, attached to first login — cosmetic clutter + correctness risk. |
| 2 | `hr.exit.clearance` inconsistent `compute_sudo` and `store` for `all_assets_returned`, `is_fully_cleared` | Registry `_register_hook` | Same compute used for sudo/non-sudo and stored/non-stored fields → clearance flags can be stale/wrong. Split compute methods or align attributes. **Correctness risk — fix soon.** |
| 3 | `odoo.osv` DeprecationWarning | `kankriya_pricelist_management/models/pricelist_dashboard_backend.py:5` (`from odoo.osv import expression`) | Works in 19, will break in future version. Change to `from odoo.fields import Domain` per warning. |
| 4 | SyntaxWarning: invalid escape `'\d'` ×3 | `kankriya_inventory_management/module/stock_move_line_inherit.py:44,53,59` | Regex strings not raw — use `r"..."`. Future Python will hard-error. |
| 5 | Missing `author` in manifest | `kankriya_record_cleaner`, `kankriya_inventory_management` | Cosmetic only. |
| 6 | `res.config.settings.intercompany_grn_mode` selection ignored (related field) | settings field def | Attribute does nothing on related field — remove or restructure. |
| 7 | `purchase.order.line.short_close_qty`: unknown param `tracking` | field def | Remove param or whitelist via `_valid_field_parameter`. Cosmetic/log noise. |
| 8 | Missing not-null constraint on `roll.customer.change.line.requested_by_id` | schema | DB drift warning; add constraint if intended non-null. |

None of these caused any request failure in the excerpt (all 200s). Items 1–2 are correctness risks, 3–4 are future-breakage risks.

---

## 8. Key findings & recommendations

### Findings
1. **Odoo is fast; the loop is the story.** Server processing: me ~14 ms, logout ~65 ms, login ~170 ms. The dominant pattern in this log is a single sequential client pacing at 5 req/s, repeating login→me blocks of 10 for minutes, then a ~300-request logout flood. If the intent was a one-off login test, the test app loop/retry never stopped — check the execution/console run that was started around 13:05 IST and again at 13:20 IST (it survived the Odoo restart and resumed immediately, queuing 4 requests during the 10-min downtime that completed cold at 07:50:40).
2. **HTTP 200 everywhere, but that ≠ business success.** Log has no bodies. Steady login = 84–85 queries matches the token-write success path (cold successes were 121–129 queries = 84 + cold-cache overhead), so steady logins very likely succeeded. Verify with one curl (below) rather than assuming.
3. **Login/logout write cascade is the main server cost in this API.** 83–85 queries + full ORM write/audit chain per auth call. At 5 req/s that's trivial for the server, but under real concurrency (100s of employees logging in at shift start) this multiplies: 100 logins ≈ 8,400 queries + audit-log rows. Optimize (§ recommendations).
4. **No errors, no slow queries, no saturation** in excerpt. DB time consistently ~0.27 ms/query. No request approached worker limits (no limit warnings).
5. **Biometric sync is dead on this instance** (localhost:3000 Node API not present in odoo.sh) — punches not syncing, ERROR spam every cron run.
6. **Restart cold-start penalty is real but one-off:** first requests after restart pay ~5 s (registry queue) + ~0.4 s DB warm-up. odoo.sh restarts (deploy/sleep) will cause this for the first caller(s).

### Recommendations
**Odoo.sh / kankriya_hrms side:**
1. Make token write cheap: in `authenticate_app_user` use `emp.with_context(tracking_disable=True, mail_create_nolog=True).sudo().write(...)`, and exempt app-token fields from `kankriya_audit_log` write_full (audit the login event once, not per-field write cascade). Target: login queries 85 → <20, remaining ~145 ms → ~110 ms (hash remains).
2. Check app-password hashing cost (~100 ms inferred). If pbkdf2 iterations are high, that's the standard login cost — acceptable, but document it; don't lower security silently.
3. Fix warnings #1 (bank fields searchable) and #2 (hr.exit.clearance compute split) — correctness.
4. Fix deprecations #3 (odoo.osv) and #4 (raw regex strings) before a forced upgrade breaks startup.
5. Biometric cron: set real Node API URL reachable from odoo.sh, or disable job 82 on stage.

**Test app side:**
6. Stop the infinite loop: the login→me repeat (and sequential bulk logout) should terminate when the run's user list is exhausted. Add run-level stop + max-iterations, and check why it resumed automatically after the 10-min Odoo downtime.
7. Reuse one `httpx.Client` (keep-alive, HTTP/1.1) per worker instead of a new client per request (`hrms_token.py:_client()` per call) — removes per-request TCP/TLS handshake, which is the main chunk of the ~2 s client latency seen in concurrent Dec-9 Locust runs.
8. If a load test is intended, sequential 5 req/s proves nothing about Odoo capacity. Use the Locust runner with distinct identities per VU (login once in `on_start`, as `runtime_locustfile.py` already does) — the current Dec-10 pattern (re-login every cycle via console-style authenticate+me) measures password hashing + write cascade, not steady-state API throughput.

### Verify in 1 minute (log cannot show bodies)
```bash
# 1) Login — check status/token in body and real client latency
time curl -s -X POST https://<your-stage>.odoo.com/api/v1/hrms/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"employee_code":"ANM001","password":"<app password>"}'

# 2) Me with token from (1)
curl -s https://<your-stage>.odoo.com/api/v1/hrms/auth/me -H "Authorization: Bearer <token>"

# 3) Logout, then re-call me with same token (expect 401 if one-token-per-employee semantics hold)
curl -s -X POST https://<your-stage>.odoo.com/api/v1/hrms/auth/logout -H "Authorization: Bearer <token>"
```

---

## 9. Confidence notes
- **Verified from log + Odoo 19 source:** perf-number decoding (netsvc.PerfFilter), login write cascade call chain (stack trace in log), timings/query-count ranges, restart sequence, biometric cron failure cause.
- **Inferred (labelled above):** exact request counts (rate × duration estimates from a partial excerpt), ~100 ms password-hash share of login (difference between login and logout remaining times), distinct-employee interpretation of blocks of 10, client pacing mechanism (`sleep(0.2)`-style).
- **Not in log:** response bodies, employee identity per request, business success/failure inside 200 envelopes, anything before 07:35:56 or after 07:53:29 UTC.

---

## Addendum (later log excerpt, 07:52–08:20 UTC, branch hrms_stage)

Second excerpt continues from 07:52:09 and adds two more shutdown/restart cycles
(07:56:47→08:06:57 downtime 10m10s; 08:10:17→08:17:35 downtime 7m18s) plus a
second logout flood after the 08:06 restart (08:07:05–08:08:12, ~300 requests,
84 queries warm, first 4 cold at 106–124 queries / ~5 s total). Bank-field
warnings this cycle trace to `api_app_logout` (`app_auth_api.py:61`,
`write({'app_api_token': False, 'app_token_expiry': False})`) — direct evidence
logout performs the full hr.employee write cascade. Biometric cron (82) failed
5 more times (07:54:40, 08:08:04, 08:09:04, 08:18:41, 08:19:41).

After the final restart (08:17:35) there are **no HRMS API calls** in the
remainder of the log. First hits are from Azure-range IP 52.112.125.9
(probe-like GET /odoo/expenses 303 + /web/login 200) taking the cold penalty
(~4 s remaining), followed by human browser use from 42.104.122.193: admin web
logins succeed at 08:18:41, 08:19:01, 08:20:24 (one failed login for
shreeshreeja1234@gmail.com at 08:19:00, 5 queries). Heaviest web calls:
`hr.attendance/get_gantt_data` 1,252 queries (~1.12 s), `sale.order/web_save`
640 queries (~1.03 s), `mail.compose.message/onchange` 179 queries with
4.405 s remaining during sale.order PDF generation (wkhtmltopdf). Payroll cron
(68) ran clean (0.07 s) but re-triggered bank-field warnings via auditlog
create. Still zero HTTP 5xx across both excerpts; 303s are normal
unauthenticated redirects to /web/login.

### Addendum 2 — permission API simultaneous with browser use, 08:27–08:54 UTC

This excerpt finally contains a true overlap sample. From 08:27:50 to
08:28:27, `POST /api/v1/hrms/permissions/apply` runs at ~200 ms pacing
(~180 requests, estimate) while browser calls from the same NAT IP interleave
every few seconds: `res.partner/web_read` (35 queries, ~35–47 ms total) +
`mail/thread/messages` + `mail/data` bursts (~10 bursts), `res.partner/
web_search_read` (21 queries, ~50–83 ms), and `hr.overtime/onchange`
(1 query, ~5 ms). Permission apply itself: always 45 queries, DB typically
13–24 ms, remaining 26–45 ms, total typically ~40–65 ms. Immediately after
browser bursts a few applies spike in DB time (40–58 ms, total 69–97 ms:
08:27:57.625, 08:27:59.511, 08:28:06.786, 08:28:17.650), then return to normal
within 1–2 requests. All 200, no 5xx. Conclusion: light browser use adds only
transient DB-time spikes to an already-fast API; no queueing blow-up. (No
permission-only baseline exists in the earlier excerpts, so this is within-
segment evidence, not a controlled A/B.)

After the permission run ends (08:28:27), browser partner browsing continues
alone, then five more shutdown/restart cycles hit within 24 minutes
(08:30:47, 08:37:09, 08:40:29, 08:44:25, 08:51:29; downtimes 62 s–3m42s).
Notable first-after-restart hits: `hr.overtime/web_save` 08:33:43 cold
(194 queries, DB 94 ms, remaining 5.430 s — queued during startup), followed
by fast warm submit/approve (37–48 ms); websocket `on_closed` cold hits at
08:38:18 (remaining 5.133 s, pid 39 worker) and 08:54:52 (4.603 s); a brief
RPC/cron worker at 08:44 (pool max=14, `/json/2/ir.cron/acquire_job` from
internal 10.0.56.236, total ~5.07 s, shutdown 14 s after ready). Friend IPs
(152.57.86.42, 157.51.28.89) browse payslip dashboard warm at 08:47:59
(39–62 queries, 77–224 ms) amid websocket peek traffic. Bank-field warnings
now also trigger via `hr_time_requests.create`, mail-presence writes, and
`ir.cron.progress` creates — same auditlog cascade. Biometric cron failed
5 more times. Still zero HTTP 5xx.
