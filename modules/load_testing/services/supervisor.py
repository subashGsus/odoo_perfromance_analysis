"""Locust subprocess supervisor.

The supervisor thread owns one Locust process per execution: builds the
manifest (credentials file, deleted after the run), launches Locust via an
argv LIST with shell=False (never user-supplied shell strings), tails the
JSONL events into metrics, samples runner-host CPU/memory (psutil), and
finalizes results + execution status when the process exits or a stop is
requested. In production this runs inside a Celery worker thread; locally
(Celery eager) the API launches the same supervisor thread and returns.
"""
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.utils import timezone as dj_timezone

from modules.load_testing.models import SystemMetric
from modules.test_execution.models import ExecutionStatus, TestExecution, TestExecutionLog

from .allocation import allocate_users
from .ingestion import MetricsIngestor, build_endpoint_map
from .manifest import build_manifest

_REGISTRY = {}
_REGISTRY_LOCK = threading.Lock()


def _log(execution, level, message, metadata=None):
    TestExecutionLog.objects.create(
        execution=execution, level=level, message=str(message)[:5000], metadata=metadata or {})


def locustfile_path(configuration):
    return (Path(settings.BASE_DIR) / "modules" / "load_testing" / "locustfiles"
            / "runtime_locustfile.py")


def build_locust_command(configuration, base_url):
    return [
        sys.executable, "-m", "locust",
        "-f", str(locustfile_path(configuration)),
        "--headless",
        "--users", str(configuration.user_count),
        "--spawn-rate", str(configuration.spawn_rate),
        "--run-time", f"{int(configuration.duration_seconds)}s",
        "--host", base_url,
    ]


def is_supervised(execution_id):
    with _REGISTRY_LOCK:
        entry = _REGISTRY.get(str(execution_id))
    return bool(entry and entry["thread"].is_alive())


def launch_execution(execution_id):
    """Start the supervisor thread for an execution (idempotent while alive)."""
    key = str(execution_id)
    with _REGISTRY_LOCK:
        existing = _REGISTRY.get(key)
        if existing and existing["thread"].is_alive():
            return False
        stop_event = threading.Event()
        holder = {"stop_event": stop_event, "process": None, "thread": None}
        thread = threading.Thread(
            target=_supervise, args=(key, stop_event), daemon=True,
            name=f"locust-supervisor-{key[:8]}")
        holder["thread"] = thread
        _REGISTRY[key] = holder
    thread.start()
    return True


def request_pause(execution_id):
    """SIGSTOP the Locust process (pause). Returns True if a live process was paused."""
    return _signal_process(execution_id, "pause")


def request_resume(execution_id):
    """SIGCONT the Locust process (resume). Returns True if a live process was resumed."""
    return _signal_process(execution_id, "resume")


def _signal_process(execution_id, action):
    import signal as signal_module

    with _REGISTRY_LOCK:
        entry = _REGISTRY.get(str(execution_id))
    if not entry:
        return False
    proc = entry.get("process")
    if proc is None or proc.poll() is not None:
        return False
    try:
        if action == "pause":
            os.kill(proc.pid, signal_module.SIGSTOP)
        else:
            os.kill(proc.pid, signal_module.SIGCONT)
        return True
    except Exception:
        return False


def request_stop(execution_id):
    """Signal graceful stop. Returns True if a live supervisor was signalled."""
    with _REGISTRY_LOCK:
        entry = _REGISTRY.get(str(execution_id))
    if entry and entry["thread"].is_alive():
        entry["stop_event"].set()
        proc = entry.get("process")
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        return True
    return False


def _sample_system_metric(execution, process):
    try:
        import psutil

        proc = psutil.Process(process.pid)
        return SystemMetric(
            execution=execution, bucket_start=dj_timezone.now(),
            cpu_percent=proc.cpu_percent(interval=0), memory_mb=proc.memory_info().rss / 1024 / 1024,
            source="locust_runner")
    except Exception:
        return None


def _supervise(execution_id, stop_event):
    execution = None
    ingestor = None
    manifest_path = None
    cancelled = False
    exit_code = None
    try:
        execution = TestExecution.objects.select_related("configuration__environment").get(pk=execution_id)
        configuration = execution.configuration
        execution.status = ExecutionStatus.INITIALIZING
        execution.save(update_fields=["status", "updated_at"])
        _log(execution, "info", "Supervisor starting execution.")

        users = allocate_users(configuration)
        snapshot = execution.config_snapshot or {}
        snapshot["allocated_codes"] = [u.employee_code for u in users]
        snapshot["allocated_count"] = len(users)
        execution.config_snapshot = snapshot
        manifest = build_manifest(configuration, users)

        environment = configuration.environment
        run_dir = Path(settings.BASE_DIR) / "media" / "locust_runs" / str(execution.pk)
        run_dir.mkdir(parents=True, exist_ok=True)
        execution.run_dir = str(run_dir)
        manifest_path = run_dir / "manifest.json"
        events_path = run_dir / "events.jsonl"
        summary_path = run_dir / "summary.json"
        log_path = run_dir / "locust.log"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        try:
            os.chmod(manifest_path, 0o600)
        except Exception:
            pass
        events_path.touch(exist_ok=True)

        env_extra = {
            "LOCUST_RUN_MANIFEST": str(manifest_path),
            "LOCUST_EVENTS_FILE": str(events_path),
            "LOCUST_SUMMARY_FILE": str(summary_path),
        }
        argv = build_locust_command(configuration, manifest["base_url"])
        _log(execution, "info", f"Launching Locust: users={configuration.user_count} "
                                f"spawn={configuration.spawn_rate}/s duration={configuration.duration_seconds}s "
                                f"auth={manifest['auth_type']} class={manifest['user_class']}")
        started_at = dj_timezone.now()
        with open(log_path, "ab") as log_fh:
            process = subprocess.Popen(
                argv, cwd=str(settings.BASE_DIR), env={**os.environ, **env_extra},
                stdout=log_fh, stderr=subprocess.STDOUT, shell=False)
            with _REGISTRY_LOCK:
                if str(execution_id) in _REGISTRY:
                    _REGISTRY[str(execution_id)]["process"] = process
            execution.locust_pid = process.pid
            execution.status = ExecutionStatus.RUNNING
            execution.started_at = started_at
            execution.save(update_fields=["status", "started_at", "locust_pid", "run_dir",
                                          "config_snapshot", "updated_at"])
            _log(execution, "info", f"Locust pid={process.pid} run_dir={run_dir}")

            ingestor = MetricsIngestor(execution, build_endpoint_map(environment))
            last_persist = time.monotonic()
            last_metric = 0.0
            deadline = time.monotonic() + int(configuration.duration_seconds) + 180
            while True:
                if stop_event.is_set() and process.poll() is None:
                    cancelled = True
                    _log(execution, "warning", "Stop requested — terminating Locust gracefully.")
                    try:
                        process.terminate()
                    except Exception:
                        pass
                    try:
                        process.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        process.kill()
                    break
                if process.poll() is not None:
                    break
                if time.monotonic() > deadline:
                    _log(execution, "error", "Safety deadline exceeded — killing Locust.")
                    process.kill()
                    break
                ingestor.ingest_available(events_path)
                now_mono = time.monotonic()
                if now_mono - last_persist >= 10:
                    ingestor.persist_buckets()
                    execution.spawned_users = ingestor.spawned_users
                    execution.authenticated_users = ingestor.authenticated_users
                    execution.login_success = ingestor.authenticated_users
                    execution.login_failures = ingestor.login_failures
                    req, err = ingestor.totals()
                    execution.total_requests = req
                    execution.total_errors = err
                    execution.save(update_fields=[
                        "spawned_users", "authenticated_users", "login_success",
                        "login_failures", "total_requests", "total_errors", "updated_at"])
                    last_persist = now_mono
                if now_mono - last_metric >= 10:
                    metric = _sample_system_metric(execution, process)
                    if metric:
                        metric.save()
                    last_metric = now_mono
                time.sleep(2)
            exit_code = process.poll()
            if exit_code is None:
                try:
                    exit_code = process.wait(timeout=10)
                except Exception:
                    exit_code = -1

        if execution is not None and ingestor is not None:
            ingestor.ingest_available(events_path)
            finished_at = dj_timezone.now()
            summary = ingestor.finalize(finished_at=finished_at)
            execution.refresh_from_db()
            execution.finished_at = finished_at
            planned = int((execution.config_snapshot or {}).get("user_count") or configuration.user_count)
            spawned, authenticated = summary["spawned"], summary["authenticated"]
            warnings = []
            if spawned != planned:
                warnings.append(f"spawned {spawned} != planned {planned}")
            if authenticated != planned:
                warnings.append(f"authenticated {authenticated} != planned {planned}")
            if summary["malformed_lines"]:
                warnings.append(f"{summary['malformed_lines']} malformed event lines skipped")
            if cancelled or stop_event.is_set():
                execution.status = ExecutionStatus.CANCELLED
            elif exit_code not in (0, None) and summary["requests"] == 0:
                tail = ""
                try:
                    tail = (run_dir / "locust.log").read_text(encoding="utf-8", errors="ignore")[-2000:]
                except Exception:
                    pass
                execution.status = ExecutionStatus.FAILED
                execution.error_message = f"Locust exited {exit_code}. Log tail:\n{tail}"
            elif warnings:
                execution.status = ExecutionStatus.COMPLETED_WITH_WARNINGS
            else:
                execution.status = ExecutionStatus.COMPLETED
            execution.save(update_fields=["status", "finished_at", "error_message", "updated_at"])
            _log(execution, "info",
                 f"Finalized status={execution.status} spawned={spawned}/{planned} "
                 f"authenticated={authenticated}/{planned} requests={summary['requests']} "
                 f"errors={summary['errors']}" + (f" warnings={'; '.join(warnings)}" if warnings else ""),
                 metadata={"summary": summary, "exit_code": exit_code})
            try:
                from modules.monitoring.services.issues import analyze_execution

                created = analyze_execution(execution)
                _log(execution, "info", f"Bottleneck analysis: {len(created)} issue(s) recorded.")
            except Exception as exc:
                _log(execution, "warning", f"Bottleneck analysis skipped: {type(exc).__name__}: {exc}")
            try:
                from modules.notifications.services.notify import notify_user

                level = "success" if execution.status == ExecutionStatus.COMPLETED else (
                    "error" if execution.status == ExecutionStatus.FAILED else "warning")
                notify_user(
                    execution.created_by,
                    f"Execution {execution.status}",
                    f"{execution.planned_users} VU planned, {execution.authenticated_users} authenticated, "
                    f"{execution.total_requests} requests, {execution.total_errors} errors.",
                    level=level, link=f"/executions/{execution.pk}/results/")
            except Exception:
                pass
    except Exception as exc:  # supervisor must never die silently
        if execution is not None:
            try:
                execution.status = ExecutionStatus.FAILED
                execution.error_message = f"Supervisor error: {type(exc).__name__}: {exc}"
                execution.finished_at = dj_timezone.now()
                execution.save(update_fields=["status", "error_message", "finished_at", "updated_at"])
                _log(execution, "error", f"Supervisor failed: {type(exc).__name__}: {exc}")
            except Exception:
                pass
    finally:
        if manifest_path is not None:
            try:
                Path(manifest_path).unlink(missing_ok=True)
            except Exception:
                pass
        with _REGISTRY_LOCK:
            _REGISTRY.pop(str(execution_id), None)


def finalize_orphaned_execution(execution):
    """After a platform restart mid-run: ingest remaining events and finalize as cancelled."""
    run_dir = Path(execution.run_dir or (Path(settings.BASE_DIR) / "media" / "locust_runs" / str(execution.pk)))
    events_path = run_dir / "events.jsonl"
    environment_id = (execution.config_snapshot or {}).get("environment_id")
    from modules.environments.models import OdooEnvironment

    environment = OdooEnvironment.objects.filter(pk=environment_id).first() if environment_id else None
    ingestor = MetricsIngestor(execution, build_endpoint_map(environment) if environment else {})
    ingestor.ingest_available(events_path)
    summary = ingestor.finalize(finished_at=dj_timezone.now())
    execution.status = ExecutionStatus.CANCELLED
    execution.finished_at = dj_timezone.now()
    execution.save(update_fields=["status", "finished_at", "updated_at"])
    _log(execution, "warning", f"Orphaned execution finalized after restart: {summary}")
    return summary
