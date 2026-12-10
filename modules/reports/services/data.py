"""Report data builders — measured execution data only. No credentials anywhere:
results models hold no secrets and snapshots store host/config only (verified by tests).
"""
from modules.load_testing.models import APIExecutionResult

LIMITATIONS = [
    "Timings are client-measured from the Locust runner host; Odoo server-internal CPU/DB metrics were not obtained and are not claimed.",
    "Percentiles are computed from completed HTTP responses; timeouts/connect failures are excluded from latency stats and counted as errors.",
    "Results reflect the exact configuration snapshot in this report; changing test users, scenario or environment invalidates comparability.",
    "Write-flow executions create LOADTEST-tagged records in the target Odoo (test data); cleanup on the Odoo side is an operational step.",
]


def _execution_summary(execution):
    snapshot = execution.config_snapshot or {}
    duration = None
    if execution.started_at and execution.finished_at:
        duration = round((execution.finished_at - execution.started_at).total_seconds(), 1)
    error_rate = round(execution.total_errors / execution.total_requests * 100, 2) if execution.total_requests else 0.0
    return {
        "execution_id": str(execution.pk),
        "status": execution.status,
        "configuration": snapshot.get("configuration_name", ""),
        "environment": snapshot.get("environment_name", ""),
        "environment_type": snapshot.get("environment_type", ""),
        "base_url": snapshot.get("base_url_host", ""),
        "scenario": snapshot.get("scenario_name", ""),
        "execution_type": snapshot.get("execution_type", ""),
        "planned_users": execution.planned_users,
        "spawned_users": execution.spawned_users,
        "authenticated_users": execution.authenticated_users,
        "login_success": execution.login_success,
        "login_failures": execution.login_failures,
        "total_requests": execution.total_requests,
        "total_errors": execution.total_errors,
        "error_rate_pct": error_rate,
        "started_at": execution.started_at.isoformat() if execution.started_at else "",
        "finished_at": execution.finished_at.isoformat() if execution.finished_at else "",
        "duration_seconds": duration,
        "rps": round(execution.total_requests / duration, 2) if duration and execution.total_requests else None,
        "user_groups": [g.get("name") for g in snapshot.get("user_groups", [])],
        "spawn_rate": snapshot.get("spawn_rate"),
        "think_time": f"{snapshot.get('think_time_min')}–{snapshot.get('think_time_max')}s",
        "timeout_seconds": snapshot.get("timeout_seconds"),
    }


def _api_rows(execution):
    rows = []
    for r in execution.api_results.all():
        rows.append({
            "endpoint": f"{r.method} {r.path_label}", "method": r.method, "path": r.path_label,
            "module": r.module, "requests": r.requests, "errors": r.errors,
            "error_rate_pct": r.error_rate, "timeouts": r.timeouts,
            "avg_ms": r.avg_ms, "p50_ms": r.p50_ms, "p90_ms": r.p90_ms,
            "p95_ms": r.p95_ms, "p99_ms": r.p99_ms, "min_ms": r.min_ms, "max_ms": r.max_ms,
        })
    return rows


def _user_rows(execution):
    return [{
        "employee_code": u.employee_code, "login_ok": u.login_ok,
        "login_error_kind": u.login_error_kind, "requests": u.requests_count,
        "errors": u.errors_count,
    } for u in execution.user_results.all()]


def _module_summary(api_rows):
    modules = {}
    for row in api_rows:
        agg = modules.setdefault(row["module"] or "(custom)", {
            "module": row["module"] or "(custom)", "requests": 0, "errors": 0,
            "timeouts": 0, "_weighted": 0.0, "_with_latency": 0})
        agg["requests"] += row["requests"]
        agg["errors"] += row["errors"]
        agg["timeouts"] += row["timeouts"]
        if row["avg_ms"] is not None:
            agg["_weighted"] += row["avg_ms"] * row["requests"]
            agg["_with_latency"] += row["requests"]
    cleaned = []
    for agg in modules.values():
        entry = {k: v for k, v in agg.items() if not k.startswith("_")}
        entry["avg_ms"] = round(agg["_weighted"] / agg["_with_latency"], 2) if agg["_with_latency"] else None
        entry["error_rate_pct"] = round(entry["errors"] / entry["requests"] * 100, 2) if entry["requests"] else 0.0
        cleaned.append(entry)
    return cleaned


def module_summary(api_rows):
    return _module_summary(api_rows)


def build_execution_report_data(execution, report_type="execution_summary"):
    api_rows = _api_rows(execution)
    user_rows = _user_rows(execution)
    if report_type == "hrms":
        api_rows = [r for r in api_rows if "hrms" in r["path"].lower() and "/api/v1/hrms" in r["path"]]
    elif report_type == "manufacturing":
        api_rows = [r for r in api_rows if r["module"] == "Manufacturing"
                    or "mrp" in r["path"].lower() or "manufacturing" in r["path"].lower()
                    or "/web/dataset" in r["path"]]
    elif report_type == "error_failure":
        api_rows = [r for r in api_rows if r["errors"] > 0]
        user_rows = [u for u in user_rows if not u["login_ok"] or u["errors"] > 0]
    issues = [{
        "severity": i.severity, "rule": i.rule, "title": i.title,
        "endpoint": i.endpoint_label, "module": i.module,
        "evidence": i.evidence, "possible_cause": i.possible_cause,
        "recommendation": i.recommendation,
    } for i in execution.issues.all()]
    recommendations = []
    seen = set()
    for issue in issues:
        text = (issue["severity"], issue["recommendation"])
        if issue["recommendation"] and text not in seen:
            seen.add(text)
            recommendations.append({"severity": issue["severity"], "recommendation": issue["recommendation"]})
    return {
        "kind": "execution",
        "report_type": report_type,
        "summary": _execution_summary(execution),
        "api_rows": api_rows,
        "user_rows": user_rows,
        "module_rows": _module_summary(api_rows),
        "issues": issues,
        "recommendations": recommendations,
        "limitations": LIMITATIONS,
    }


def pct_change(base, compare):
    """Percent change from base to compare; None when not meaningful (base 0/None)."""
    if base is None or compare is None or base == 0:
        return None
    return round((compare - base) / base * 100, 2)


def _headline_metrics(summary, execution):
    api_rows = _api_rows(execution)
    worst_p95 = max((r["p95_ms"] for r in api_rows if r["p95_ms"] is not None), default=None)
    denom = summary["planned_users"] or 0
    return {
        "planned_users": summary["planned_users"],
        "login_success_rate_pct": round(summary["login_success"] / denom * 100, 2) if denom else None,
        "error_rate_pct": summary["error_rate_pct"],
        "rps": summary["rps"],
        "worst_p95_ms": worst_p95,
        "total_requests": summary["total_requests"],
        "total_errors": summary["total_errors"],
    }


def build_comparison_data(executions):
    """executions: ordered list, first is baseline. Deltas vs baseline."""
    summaries = []
    headlines = []
    endpoint_maps = []
    for execution in executions:
        summary = _execution_summary(execution)
        summaries.append(summary)
        headlines.append(_headline_metrics(summary, execution))
        endpoint_maps.append({f"{r['method']} {r['path']}": r for r in _api_rows(execution)})

    metric_keys = ["login_success_rate_pct", "error_rate_pct", "rps", "worst_p95_ms",
                   "total_requests", "total_errors"]
    deltas = []
    baseline = headlines[0] if headlines else {}
    for idx in range(1, len(headlines)):
        for key in metric_keys:
            deltas.append({
                "execution": summaries[idx]["execution_id"][:8],
                "metric": key,
                "baseline": baseline.get(key),
                "value": headlines[idx].get(key),
                "delta_pct": pct_change(baseline.get(key), headlines[idx].get(key)),
            })

    endpoint_deltas = []
    if endpoint_maps:
        common = set(endpoint_maps[0].keys())
        for other in endpoint_maps[1:]:
            common &= set(other.keys())
        for endpoint in sorted(common):
            base_p95 = endpoint_maps[0][endpoint]["p95_ms"]
            for idx in range(1, len(endpoint_maps)):
                compare_p95 = endpoint_maps[idx][endpoint]["p95_ms"]
                endpoint_deltas.append({
                    "endpoint": endpoint,
                    "baseline_p95_ms": base_p95,
                    "execution": summaries[idx]["execution_id"][:8],
                    "p95_ms": compare_p95,
                    "delta_pct": pct_change(base_p95, compare_p95),
                })
    return {
        "kind": "comparison",
        "report_type": "comparison",
        "summaries": summaries,
        "headlines": headlines,
        "deltas": deltas,
        "endpoint_deltas": endpoint_deltas,
        "limitations": LIMITATIONS,
    }
