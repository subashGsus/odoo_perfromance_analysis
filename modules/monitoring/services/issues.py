"""Rule-based bottleneck analysis over MEASURED execution results.

Every PerformanceIssue stores:
- evidence: the exact measured numbers that triggered the rule
- possible_cause: prefixed "Hypothesis:" — an unverified explanation, kept
  strictly separate from evidence (prompt §12)
- recommendation: concrete next check/fix step

Re-running analysis upserts by (execution, rule, endpoint_label), so counts
stay stable and evidence refreshes after re-runs.
"""
from modules.monitoring.models import PerformanceIssue, Severity

# Thresholds (documented constants; tune in code review, not from run data)
LOGIN_FAIL_WARN, LOGIN_FAIL_CRIT = 0.10, 0.25
ENDPOINT_ERROR_WARN, ENDPOINT_ERROR_CRIT = 5.0, 20.0
OVERALL_ERROR_WARN, OVERALL_ERROR_CRIT = 10.0, 30.0
P95_WARN_MS, P95_CRIT_MS = 4000.0, 10000.0
TAIL_GAP_RATIO = 2.0


def _upsert(execution, rule, severity, title, endpoint_label, module, evidence, cause, recommendation):
    issue, created = PerformanceIssue.objects.update_or_create(
        execution=execution, rule=rule, endpoint_label=endpoint_label,
        defaults={
            "severity": severity, "title": title, "module": module,
            "evidence": evidence, "possible_cause": f"Hypothesis (unverified): {cause}",
            "recommendation": recommendation,
        })
    return created


def analyze_execution(execution):
    """Analyze one finalized execution. Returns list of created issue rows."""
    created_issues = []
    planned = execution.planned_users or 0
    spawned = execution.spawned_users or 0
    authenticated = execution.authenticated_users or 0
    login_failures = execution.login_failures or 0
    total_requests = execution.total_requests or 0
    total_errors = execution.total_errors or 0
    duration_seconds = None
    if execution.started_at and execution.finished_at:
        duration_seconds = max(1.0, (execution.finished_at - execution.started_at).total_seconds())

    def add(created):
        created_issues.append(created)

    # Spawn verification mismatch
    if planned and (spawned != planned or authenticated != planned):
        add(_upsert(
            execution, "spawn_mismatch", Severity.WARNING,
            "Spawned/authenticated users differ from planned count", "", "",
            {"planned": planned, "spawned": spawned, "authenticated": authenticated},
            "runner host saturating, ramp too aggressive, or auth endpoint rejecting under load.",
            "Re-run with lower spawn rate; check Live Monitor login errors and runner CPU."))

    # Login failures
    if planned and login_failures:
        rate = login_failures / planned
        severity = Severity.CRITICAL if rate > LOGIN_FAIL_CRIT else Severity.WARNING
        add(_upsert(
            execution, "login_failure_rate", severity,
            f"{login_failures} of {planned} virtual users failed login ({rate:.0%})", "", "Auth",
            {"planned": planned, "authenticated": authenticated, "login_failures": login_failures,
             "failure_rate": round(rate, 4)},
            "auth endpoint saturating, token/session contention, or credential problems on specific identities.",
            "Check user-wise results for which identities failed; inspect login endpoint P95 separately."))

    # Overall error rate
    if total_requests:
        overall_rate = total_errors / total_requests * 100
        if overall_rate > OVERALL_ERROR_WARN:
            severity = Severity.CRITICAL if overall_rate > OVERALL_ERROR_CRIT else Severity.WARNING
            add(_upsert(
                execution, "overall_error_rate", severity,
                f"Overall error rate {overall_rate:.1f}% ({total_errors}/{total_requests})", "", "",
                {"requests": total_requests, "errors": total_errors, "error_rate_pct": round(overall_rate, 2)},
                "one or more endpoints failing (see endpoint issues below) or Odoo workers saturated.",
                "Fix the worst endpoint first (sorted in Results), then re-run the same config for comparison."))

    # Throughput sanity at high concurrency
    if planned >= 100 and duration_seconds and total_requests:
        rps = total_requests / duration_seconds
        if rps < 2.0:
            add(_upsert(
                execution, "low_throughput_high_concurrency", Severity.WARNING,
                f"Low throughput ({rps:.2f} req/s) at {planned} planned users", "", "",
                {"planned_users": planned, "duration_seconds": round(duration_seconds, 1),
                 "total_requests": total_requests, "rps": round(rps, 3)},
                "runner host CPU saturation or Odoo response times dominating think time.",
                "Compare runner CPU chart with avg latency; scale runner hosts before concluding Odoo limits."))

    # Per-endpoint rules
    for row in execution.api_results.all():
        label = f"{row.method} {row.path_label}"
        evidence_base = {
            "endpoint": label, "module": row.module, "requests": row.requests,
            "errors": row.errors, "error_rate_pct": row.error_rate, "timeouts": row.timeouts,
            "avg_ms": row.avg_ms, "p50_ms": row.p50_ms, "p95_ms": row.p95_ms, "p99_ms": row.p99_ms,
        }
        if row.requests >= 10 and row.error_rate >= 99.0:
            add(_upsert(
                execution, "endpoint_all_failing", Severity.CRITICAL,
                f"Endpoint failing on every request: {label}", label, row.module, evidence_base,
                "endpoint missing/not deployed (404), wrong payload for this environment, or a server-side bug on this route.",
                "Reproduce with a single API test case (API Testing page) and inspect the Odoo log for this route."))
        elif row.error_rate > ENDPOINT_ERROR_WARN:
            severity = Severity.CRITICAL if row.error_rate > ENDPOINT_ERROR_CRIT else Severity.WARNING
            add(_upsert(
                execution, "endpoint_error_rate", severity,
                f"High error rate on {label} ({row.error_rate:.1f}%)", label, row.module, evidence_base,
                "route saturating or intermittently failing under concurrent load.",
                "Re-run single-user API test to separate deterministic failures from load-induced ones."))
        if row.p95_ms and row.p95_ms > P95_WARN_MS:
            severity = Severity.CRITICAL if row.p95_ms > P95_CRIT_MS else Severity.WARNING
            add(_upsert(
                execution, "endpoint_p95_high", severity,
                f"High P95 latency on {label} ({row.p95_ms:.0f} ms)", label, row.module, evidence_base,
                "slow ORM/search path, missing index, or worker contention on this route.",
                "Repeat at 10x lower concurrency: if P95 stays high it is not load — profile this single endpoint."))
        if row.p95_ms and row.p99_ms and row.p99_ms > TAIL_GAP_RATIO * row.p95_ms and row.p99_ms > P95_WARN_MS:
            add(_upsert(
                execution, "endpoint_tail_latency", Severity.WARNING,
                f"Tail-latency spike on {label} (P99 {row.p99_ms:.0f} ms vs P95 {row.p95_ms:.0f} ms)",
                label, row.module, evidence_base,
                "occasional slow queries, lock waits, GC pauses, or worker recycling under load.",
                "Check whether spikes cluster in time (Live Monitor) or spread evenly."))
        # Sudden spike: first-third vs last-third median P95 proxy (avg of bucket avgs)
        if row.p95_ms and row.requests >= 30:
            buckets = list(execution.metrics.filter(path_label=row.path_label, method=row.method)
                           .exclude(sum_ms=0).order_by("bucket_start").values_list("sum_ms", "requests"))
            if len(buckets) >= 6:
                third = max(1, len(buckets) // 3)
                def _avg(rows):
                    return sum(s for s, _ in rows) / max(1, sum(c for _, c in rows))
                first_avg = _avg(buckets[:third])
                last_avg = _avg(buckets[-third:])
                if first_avg > 0 and last_avg > 1.5 * first_avg:
                    add(_upsert(
                        execution, "endpoint_sudden_spike", Severity.WARNING,
                        f"Sudden latency spike on {label} (avg {first_avg:.0f}ms → {last_avg:.0f}ms)",
                        label, row.module,
                        {**evidence_base, "first_third_avg_ms": round(first_avg, 1),
                         "last_third_avg_ms": round(last_avg, 1),
                         "spike_ratio": round(last_avg / first_avg, 2),
                         "buckets": len(buckets)},
                        "Odoo worker saturation or a slow-query incident emerging late in the run.",
                        "Open Live Monitor for this run and check whether the spike starts at a specific concurrency level."))
        if row.timeouts and row.requests and row.timeouts >= max(5, 0.05 * row.requests):
            add(_upsert(
                execution, "endpoint_timeouts", Severity.WARNING,
                f"Frequent timeouts on {label} ({row.timeouts} of {row.requests})", label, row.module,
                evidence_base,
                "route processing exceeds client timeout under concurrency (queueing in Odoo workers).",
                "Lower concurrency and compare timeout counts; inspect Odoo worker limits (workers/limit_time_cpu)."))
    return created_issues


def analyze_execution_by_id(execution_id):
    from modules.test_execution.models import TestExecution

    execution = TestExecution.objects.get(pk=execution_id)
    return analyze_execution(execution)
