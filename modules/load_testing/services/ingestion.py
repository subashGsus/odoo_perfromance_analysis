"""JSONL event ingestion → 5s buckets (PerformanceMetric) + final results.

Percentiles are computed EXACTLY from event latencies at finalize time
(completed HTTP responses only; timeouts/connect failures have no response
time and are counted as errors/timeouts, excluded from latency stats).
"""
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from django.db import transaction

from modules.api_registry.models import APIEndpoint
from modules.load_testing.models import (
    APIExecutionResult,
    PerformanceMetric,
    UserExecutionResult,
)

BUCKET = 5  # seconds


def percentile(sorted_values, pct):
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    rank = (pct / 100) * (len(sorted_values) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return float(sorted_values[int(rank)])
    frac = rank - low
    return float(sorted_values[low] * (1 - frac) + sorted_values[high] * frac)


def _parse_ts(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return datetime.now(timezone.utc)


def _bucket_start(dt):
    epoch = int(dt.timestamp())
    return datetime.fromtimestamp(epoch - (epoch % BUCKET), tz=timezone.utc)


def build_endpoint_map(environment):
    qs = APIEndpoint.objects.filter(is_deleted=False)
    mapping = {}
    for endpoint in qs.filter(environment=environment).values("id", "method", "path"):
        mapping[(endpoint["method"], endpoint["path"])] = endpoint["id"]
    for endpoint in qs.filter(environment__isnull=True).values("id", "method", "path"):
        mapping.setdefault((endpoint["method"], endpoint["path"]), endpoint["id"])
    return mapping


def _new_bucket():
    return {"requests": 0, "errors": 0, "timeouts": 0, "sum_ms": 0.0,
            "min_ms": None, "max_ms": None, "login_success": 0, "login_failures": 0}


class MetricsIngestor:
    def __init__(self, execution, endpoint_map=None):
        self.execution = execution
        self.endpoint_map = endpoint_map or {}
        self._offset = 0
        self.buckets = {}
        self.api_aggs = {}
        self.user_aggs = {}
        self.login_attempted = set()
        self.login_succeeded = set()
        self.malformed_lines = 0

    # -- recording -----------------------------------------------------------
    def _bucket(self, key):
        return self.buckets.setdefault(key, _new_bucket())

    def record(self, event):
        if not isinstance(event, dict):
            return
        step = str(event.get("step") or "")
        code = str(event.get("user_code") or "")
        method = str(event.get("method") or "")
        path_label = str(event.get("path_label") or "")
        module = str(event.get("module") or "")
        ok = bool(event.get("ok"))
        kind = str(event.get("error_kind") or ("ok" if ok else "business"))
        latency = event.get("latency_ms")
        status = event.get("status")
        endpoint_id = self.endpoint_map.get((method, path_label))
        bucket_dt = _bucket_start(_parse_ts(event.get("ts")))

        for key in ((bucket_dt, None, "", "", ""), (bucket_dt, endpoint_id, path_label, method, module)):
            agg = self._bucket(key)
            agg["requests"] += 1
            if not ok:
                agg["errors"] += 1
            if kind == "timeout":
                agg["timeouts"] += 1
            if status is not None and latency is not None:
                value = float(latency)
                agg["sum_ms"] += value
                agg["min_ms"] = value if agg["min_ms"] is None else min(agg["min_ms"], value)
                agg["max_ms"] = value if agg["max_ms"] is None else max(agg["max_ms"], value)
            if step == "login":
                if ok:
                    agg["login_success"] += 1
                else:
                    agg["login_failures"] += 1

        api_key = (method, path_label, module, endpoint_id)
        api_agg = self.api_aggs.setdefault(api_key, {
            "requests": 0, "errors": 0, "timeouts": 0, "latencies": []})
        api_agg["requests"] += 1
        if not ok:
            api_agg["errors"] += 1
        if kind == "timeout":
            api_agg["timeouts"] += 1
        if status is not None and latency is not None:
            api_agg["latencies"].append(float(latency))

        user_agg = self.user_aggs.setdefault(code, {"requests": 0, "errors": 0})
        user_agg["requests"] += 1
        if not ok:
            user_agg["errors"] += 1
        if step == "login" and code and code not in self.login_attempted:
            self.login_attempted.add(code)
            user_agg["login_ok"] = ok
            user_agg["login_error_kind"] = "" if ok else kind
            if ok:
                self.login_succeeded.add(code)

    # -- file tail -------------------------------------------------------------
    def ingest_available(self, events_path):
        path = Path(events_path)
        if not path.exists():
            return 0
        data = path.read_bytes()
        if len(data) <= self._offset:
            return 0
        chunk = data[self._offset:]
        last_newline = chunk.rfind(b"\n")
        if last_newline < 0:
            return 0
        complete = chunk[:last_newline + 1]
        self._offset += len(complete)
        count = 0
        for line in complete.decode("utf-8", errors="ignore").splitlines():
            if not line.strip():
                continue
            try:
                self.record(json.loads(line))
                count += 1
            except (ValueError, TypeError):
                self.malformed_lines += 1
        return count

    # -- counters ----------------------------------------------------------------
    @property
    def spawned_users(self):
        return len(self.login_attempted)

    @property
    def authenticated_users(self):
        return len(self.login_succeeded)

    @property
    def login_failures(self):
        return len(self.login_attempted - self.login_succeeded)

    def totals(self):
        requests = sum(a["requests"] for a in self.api_aggs.values())
        errors = sum(a["errors"] for a in self.api_aggs.values())
        return requests, errors

    # -- persistence -------------------------------------------------------------
    def persist_buckets(self):
        if not self.buckets:
            return
        rows = []
        for (bucket_dt, endpoint_id, path_label, method, module), agg in self.buckets.items():
            rows.append(PerformanceMetric(
                execution=self.execution, bucket_start=bucket_dt,
                endpoint_id=endpoint_id, path_label=path_label, method=method, module=module,
                requests=agg["requests"], errors=agg["errors"], timeouts=agg["timeouts"],
                sum_ms=agg["sum_ms"], min_ms=agg["min_ms"], max_ms=agg["max_ms"],
                login_success=agg["login_success"], login_failures=agg["login_failures"]))
        PerformanceMetric.objects.bulk_create(
            rows, update_conflicts=True,
            unique_fields=["execution", "bucket_start", "endpoint", "path_label", "method"],
            update_fields=["requests", "errors", "timeouts", "sum_ms", "min_ms", "max_ms",
                           "login_success", "login_failures", "updated_at"], batch_size=500)

    @transaction.atomic
    def finalize(self, finished_at=None):
        self.persist_buckets()
        execution = self.execution
        requests_total, errors_total = self.totals()

        user_rows = []
        for code, agg in self.user_aggs.items():
            if not code:
                continue
            user_rows.append(UserExecutionResult(
                execution=execution, employee_code=code,
                login_ok=bool(agg.get("login_ok")), login_error_kind=agg.get("login_error_kind", ""),
                requests_count=agg["requests"], errors_count=agg["errors"],
                finished_at=finished_at))
        if user_rows:
            UserExecutionResult.objects.filter(execution=execution).delete()
            # attach test_user FKs where codes resolve in this environment
            from modules.test_users.models import TestUser

            env_id = (execution.config_snapshot or {}).get("environment_id")
            by_code = {u.employee_code: u.pk for u in TestUser.objects.filter(
                environment_id=env_id, employee_code__in=[r.employee_code for r in user_rows])} if env_id else {}
            for row in user_rows:
                row.test_user_id = by_code.get(row.employee_code)
            UserExecutionResult.objects.bulk_create(user_rows, batch_size=500)

        api_rows = []
        for (method, path_label, module, endpoint_id), agg in self.api_aggs.items():
            latencies = sorted(agg["latencies"])
            api_rows.append(APIExecutionResult(
                execution=execution, endpoint_id=endpoint_id, method=method,
                path_label=path_label, module=module,
                requests=agg["requests"], errors=agg["errors"], timeouts=agg["timeouts"],
                avg_ms=round(sum(latencies) / len(latencies), 2) if latencies else None,
                min_ms=latencies[0] if latencies else None,
                max_ms=latencies[-1] if latencies else None,
                p50_ms=percentile(latencies, 50), p90_ms=percentile(latencies, 90),
                p95_ms=percentile(latencies, 95), p99_ms=percentile(latencies, 99)))
        if api_rows:
            APIExecutionResult.objects.filter(execution=execution).delete()
            APIExecutionResult.objects.bulk_create(api_rows, batch_size=500)

        execution.spawned_users = self.spawned_users
        execution.authenticated_users = self.authenticated_users
        execution.login_success = self.authenticated_users
        execution.login_failures = self.login_failures
        execution.total_requests = requests_total
        execution.total_errors = errors_total
        execution.save(update_fields=[
            "spawned_users", "authenticated_users", "login_success", "login_failures",
            "total_requests", "total_errors", "updated_at"])
        return {
            "spawned": self.spawned_users, "authenticated": self.authenticated_users,
            "login_failures": self.login_failures,
            "requests": requests_total, "errors": errors_total,
            "malformed_lines": self.malformed_lines,
        }
