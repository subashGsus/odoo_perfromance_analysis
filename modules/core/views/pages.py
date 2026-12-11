"""Core pages: API documentation index (read-only guide to platform APIs)."""
from django.views.generic import TemplateView

from modules.accounts.views.pages import PermissionPageMixin

SECTIONS = [
    {
        "title": "Health",
        "items": [
            ("GET", "/api/health/", "health check"),
        ],
    },
    {
        "title": "Accounts",
        "items": [
            ("GET", "/api/accounts/me/", "current user + permissions"),
            ("POST", "/api/accounts/users/<uuid>/toggle-active/", "activate/deactivate platform user"),
        ],
    },
    {
        "title": "Dashboard",
        "items": [
            ("GET", "/api/dashboard/summary/", "counts, performance cards, trends, recent activity; filters: environment, project, module, from, to"),
        ],
    },
    {
        "title": "Environments & Connections",
        "items": [
            ("GET/POST", "/api/environments/", "list/create Odoo environments"),
            ("GET/PATCH/DELETE", "/api/environments/<uuid>/", "environment detail/update/delete"),
            ("GET/POST", "/api/connections/", "list/create connections (credentials write-only)"),
            ("GET/PATCH/DELETE", "/api/connections/<uuid>/", "connection detail/update/delete"),
            ("POST", "/api/connections/<uuid>/test-connection/", "6-probe real-authentication test"),
            ("GET/POST", "/api/connections/configurations/", "auth configurations"),
        ],
    },
    {
        "title": "Test Users & Groups",
        "items": [
            ("GET/POST", "/api/test-users/", "list/create test users (masked credentials)"),
            ("GET/PATCH/DELETE", "/api/test-users/<uuid>/", "test user detail/update/delete"),
            ("POST", "/api/test-users/import/", "multipart: file + environment (CSV/Excel)"),
            ("GET/POST", "/api/user-groups/", "list/create user groups"),
            ("PUT", "/api/user-groups/<uuid>/members/", "replace group members"),
        ],
    },
    {
        "title": "API Registry & Testing",
        "items": [
            ("GET/POST", "/api/api-registry/", "list/create endpoints"),
            ("POST", "/api/api-registry/discovery/scan/", "static @http.route scan (drafts)"),
            ("POST", "/api/api-registry/discovery/openapi/", "OpenAPI JSON import (drafts)"),
            ("POST", "/api/api-registry/<uuid>/toggle-active/", "activate/deactivate endpoint"),
            ("GET/POST", "/api/api-tests/", "list/create API test cases (active endpoint only)"),
            ("POST", "/api/api-tests/<uuid>/run/", "run one case"),
            ("POST", "/api/api-tests/run-bulk/", "bulk run {case_ids, concurrency}"),
        ],
    },
    {
        "title": "Scenarios",
        "items": [
            ("GET/POST", "/api/scenarios/", "list/create scenarios"),
            ("PUT", "/api/scenarios/<uuid>/steps/", "replace all steps atomically"),
            ("POST", "/api/scenarios/<uuid>/duplicate/", "duplicate scenario"),
        ],
    },
    {
        "title": "Load Testing & Executions",
        "items": [
            ("GET/POST", "/api/load-testing/", "test configurations (VU/spawn/duration)"),
            ("GET/POST", "/api/executions/", "list executions / create from configuration"),
            ("POST", "/api/executions/<uuid>/start/", "start (production needs confirm_production_writes)"),
            ("POST", "/api/executions/<uuid>/pause/", "pause Locust process"),
            ("POST", "/api/executions/<uuid>/resume/", "resume paused execution"),
            ("POST", "/api/executions/<uuid>/stop/", "stop safely (results finalize)"),
            ("GET", "/api/executions/<uuid>/logs/", "execution logs (paginated)"),
        ],
    },
    {
        "title": "Employee Console",
        "items": [
            ("GET", "/api/executions/console/runs/<uuid>/", "run + per-employee log rows + analysis"),
            ("POST", "/api/executions/console/runs/<uuid>/refresh-status/", "refresh HR status from Odoo"),
            ("GET", "/api/executions/console/reference-data/?environment=&kind=", "expense-categories / leave-types dropdowns"),
        ],
    },
    {
        "title": "Monitoring & Browser",
        "items": [
            ("GET", "/api/monitoring/executions/<uuid>/live/", "live 5s-bucket series + logs"),
            ("GET", "/api/monitoring/issues/", "all bottleneck issues"),
            ("POST", "/api/monitoring/executions/<uuid>/analyze/", "re-run bottleneck rules"),
            ("GET/POST", "/api/browser-testing/", "browser results / run sample"),
        ],
    },
    {
        "title": "Reports",
        "items": [
            ("POST", "/api/reports/generate/", "generate {report_type, format, execution|execution_ids}"),
            ("GET", "/api/reports/", "list reports"),
            ("GET", "/api/reports/<uuid>/download/", "download file (attachment)"),
        ],
    },
    {
        "title": "Admin & Misc",
        "items": [
            ("GET", "/api/notifications/", "own notifications (?unread=true)"),
            ("POST", "/api/notifications/<uuid>/read/", "mark read"),
            ("POST", "/api/notifications/read-all/", "mark all read"),
            ("GET", "/api/audit-logs/", "audit trail (audit.view)"),
            ("GET", "/api/configuration/", "effective platform settings snapshot"),
        ],
    },
]


class ApiDocsView(PermissionPageMixin, TemplateView):
    template_name = "core/api_docs.html"
    required_permission = "dashboard.view"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["sections"] = SECTIONS
        context["breadcrumbs"] = [("Home", "/"), ("API Docs", None)]
        return context
