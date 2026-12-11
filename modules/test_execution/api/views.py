"""Execution APIs: create-from-configuration, start/stop, detail, logs + employee console."""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from modules.core.pagination import EnvelopePagination
from modules.core.permissions import PlatformPermission
from modules.core.responses import error_response, success_response
from modules.load_testing.models import TestConfiguration
from modules.test_execution.models import TestExecution
from modules.test_execution.selectors import list_executions
from modules.test_execution.serializers import TestExecutionLogSerializer, TestExecutionSerializer
from modules.test_execution.services.executions import (
    create_execution,
    pause_execution,
    resume_execution,
    start_execution,
    stop_execution,
)


class ExecutionListCreateAPIView(APIView):
    permission_classes = [PlatformPermission]

    def get_permissions(self):
        self.required_permission = "executions.view" if self.request.method == "GET" else "executions.create"
        return super().get_permissions()

    def get(self, request):
        qs = list_executions(status=request.query_params.get("status", ""),
                             environment_id=request.query_params.get("environment", "") or None,
                             search=request.query_params.get("q", ""))
        return EnvelopePagination().paginate_list(qs, TestExecutionSerializer, request, view=self)

    def post(self, request):
        config_id = request.data.get("configuration") or request.data.get("configuration_id")
        if not config_id:
            return error_response("Expected {'configuration': <uuid>}.", status=400)
        configuration = get_object_or_404(TestConfiguration, pk=config_id)
        execution = create_execution(request.user, configuration, request=request)
        return success_response("Execution created (draft).", TestExecutionSerializer(execution).data, status=201)


class ExecutionDetailAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "executions.view"

    def get(self, request, pk):
        execution = get_object_or_404(TestExecution, pk=pk)
        return success_response("Execution fetched.", TestExecutionSerializer(execution).data)


class ExecutionStartAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "executions.run"

    def post(self, request, pk):
        execution = get_object_or_404(TestExecution, pk=pk)
        confirm = bool(request.data.get("confirm_production_writes"))
        try:
            execution = start_execution(request.user, execution,
                                        confirm_production_writes=confirm, request=request)
        except DjangoValidationError as exc:
            return error_response("Cannot start execution.", errors=exc.message_dict, status=400)
        return success_response("Execution started.", TestExecutionSerializer(execution).data)


class ExecutionStopAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "executions.stop"

    def post(self, request, pk):
        execution = get_object_or_404(TestExecution, pk=pk)
        try:
            execution = stop_execution(request.user, execution, request=request)
        except DjangoValidationError as exc:
            return error_response("Cannot stop execution.", errors=exc.message_dict, status=400)
        return success_response("Stop requested.", TestExecutionSerializer(execution).data)


class ConsoleRunStatusAPIView(APIView):
    """GET run + all per-employee results + analysis summary (polled by run page)."""
    permission_classes = [PlatformPermission]
    required_permission = "executions.view"

    def get(self, request, pk):
        from modules.test_execution.models import EmployeeActionRun

        run = get_object_or_404(EmployeeActionRun, pk=pk)
        results = []
        latencies = []
        for r in run.results.all():
            # Login/logout rows have action_latency 0 — their measured delay is the total.
            sample = r.action_latency_ms or r.latency_ms
            if sample is not None:
                latencies.append(sample)
            results.append({
                "employee_code": r.employee_code, "odoo_employee_name": r.odoo_employee_name,
                "login_ok": r.login_ok, "login_latency_ms": r.login_latency_ms,
                "action_ok": r.action_ok, "http_status": r.http_status,
                "latency_ms": r.latency_ms, "action_latency_ms": r.action_latency_ms,
                "odoo_record_id": r.odoo_record_id, "odoo_state": r.odoo_state,
                "status_checked_at": r.status_checked_at.isoformat() if r.status_checked_at else None,
                "error_kind": r.error_kind, "error_message": r.error_message,
                "request_sent_at": r.request_sent_at.isoformat() if r.request_sent_at else None,
                "response_at": r.response_at.isoformat() if r.response_at else None,
                "details": r.details or {},
            })
        latencies_sorted = sorted(latencies)
        def _pct(p):
            if not latencies_sorted:
                return None
            idx = min(len(latencies_sorted) - 1, int(round(p / 100 * (len(latencies_sorted) - 1))))
            return latencies_sorted[idx]
        return success_response("Console run status.", {
            "id": str(run.pk), "action": run.action, "status": run.status,
            "environment": run.environment.name, "parameters": run.parameters,
            "total": run.total_count, "success": run.success_count,
            "failures": run.failure_count, "login_success": run.login_success_count,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "refresh_started_at": run.refresh_started_at.isoformat() if run.refresh_started_at else None,
            "refresh_finished_at": run.refresh_finished_at.isoformat() if run.refresh_finished_at else None,
            "analysis": {
                "avg_action_ms": round(sum(latencies) / len(latencies), 1) if latencies else None,
                "p50_ms": _pct(50), "p95_ms": _pct(95),
                "max_ms": latencies_sorted[-1] if latencies_sorted else None,
            },
            "results": results,
        })


class ConsoleRefreshAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "executions.run"

    def post(self, request, pk):
        from modules.test_execution.models import EmployeeActionRun
        from modules.test_execution.services.console import launch_refresh

        run = get_object_or_404(EmployeeActionRun, pk=pk)
        launch_refresh(run.pk)
        return success_response("Status refresh started — poll this run for updated Odoo states.")


class ConsoleReferenceDataAPIView(APIView):
    """Dropdown data (expense categories / leave types) via the environment probe identity."""
    permission_classes = [PlatformPermission]
    required_permission = "executions.view"

    def get(self, request):
        import httpx

        from modules.environments.models import OdooEnvironment
        from modules.odoo_connections.services.credentials import decrypt_credential
        from modules.test_execution.services.console import _adapter_for, _client_for, _default_connection

        kind = request.query_params.get("kind", "")
        env = get_object_or_404(OdooEnvironment, pk=request.query_params.get("environment", ""))
        paths = {"expense-categories": ("/api/v1/hrms/expense-categories", "categories"),
                 "leave-types": ("/api/v1/hrms/leaves/types", "leave_types")}
        if kind not in paths:
            return error_response("kind must be expense-categories or leave-types.", status=400)
        connection_obj = _default_connection(env)
        if connection_obj is None or not connection_obj.probe_username:
            return error_response("No probe identity configured for this environment.", status=400)
        adapter = _adapter_for(env, connection_obj.auth_type)
        session = adapter.authenticate({"identifier": connection_obj.probe_username,
                                        "password": decrypt_credential(connection_obj.credential_encrypted)})
        path, key = paths[kind]
        with _client_for(adapter, session) as client:
            resp = client.get(path, headers=session.auth_headers(), timeout=20.0)
        if resp.status_code != 200:
            return error_response(f"Odoo returned HTTP {resp.status_code} for {path}.", status=502)
        items = resp.json().get(key) or []
        return success_response("Reference data fetched from Odoo.",
                                {"kind": kind, "items": [{"id": i.get("id"), "name": i.get("name")} for i in items]})


class ExecutionPauseAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "executions.run"

    def post(self, request, pk):
        execution = get_object_or_404(TestExecution, pk=pk)
        try:
            execution = pause_execution(request.user, execution, request=request)
        except DjangoValidationError as exc:
            return error_response("Cannot pause execution.", errors=exc.message_dict, status=400)
        return success_response("Execution paused.", TestExecutionSerializer(execution).data)


class ExecutionResumeAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "executions.run"

    def post(self, request, pk):
        execution = get_object_or_404(TestExecution, pk=pk)
        try:
            execution = resume_execution(request.user, execution, request=request)
        except DjangoValidationError as exc:
            return error_response("Cannot resume execution.", errors=exc.message_dict, status=400)
        return success_response("Execution resumed.", TestExecutionSerializer(execution).data)


class ExecutionLogsAPIView(APIView):
    permission_classes = [PlatformPermission]
    required_permission = "executions.view"

    def get(self, request, pk):
        execution = get_object_or_404(TestExecution, pk=pk)
        qs = execution.logs.all()
        return EnvelopePagination().paginate_list(qs, TestExecutionLogSerializer, request, view=self)
