"""Root URLconf.

Pages: dashboard at '/', accounts auth at '/', platform admin under
'poweradmin'-style paths avoided to not clash with Django admin ('/admin/'):
platform administration lives at '/administration/...' (Stage-2 deviation,
documented). Other modules mount their prefix now (empty until their stage).
APIs: '/api/<module>/' per module + '/api/health/'.
"""
from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.views.static import serve

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("modules.dashboard.urls")),
    path("", include("modules.accounts.urls")),
    path("", include("modules.core.urls")),
    # Module page prefixes (skeletons until each module's stage wires real pages)
    path("environments/", include("modules.environments.urls")),
    path("connections/", include("modules.odoo_connections.urls")),
    path("test-users/", include("modules.test_users.urls")),
    path("user-groups/", include("modules.user_groups.urls")),
    path("api-registry/", include("modules.api_registry.urls")),
    path("api-tests/", include("modules.api_testing.urls")),
    path("scenarios/", include("modules.test_scenarios.urls")),
    path("hrms/", include("modules.hrms.urls")),
    path("manufacturing/", include("modules.manufacturing.urls")),
    path("load-testing/", include("modules.load_testing.urls")),
    path("browser-testing/", include("modules.browser_testing.urls")),
    path("executions/", include("modules.test_execution.urls")),
    path("monitoring/", include("modules.monitoring.urls")),
    path("reports/", include("modules.reports.urls")),
    path("notifications/", include("modules.notifications.urls")),
    path("audit-logs/", include("modules.audit_logs.urls")),
    path("configuration/", include("modules.configuration.urls")),
    # APIs (APIView classes only)
    path("api/accounts/", include("modules.accounts.api.urls")),
    path("api/dashboard/", include("modules.dashboard.api.urls")),
    path("api/environments/", include("modules.environments.api.urls")),
    path("api/connections/", include("modules.odoo_connections.api.urls")),
    path("api/test-users/", include("modules.test_users.api.urls")),
    path("api/user-groups/", include("modules.user_groups.api.urls")),
    path("api/api-registry/", include("modules.api_registry.api.urls")),
    path("api/api-tests/", include("modules.api_testing.api.urls")),
    path("api/scenarios/", include("modules.test_scenarios.api.urls")),
    path("api/hrms/", include("modules.hrms.api.urls")),
    path("api/manufacturing/", include("modules.manufacturing.api.urls")),
    path("api/load-testing/", include("modules.load_testing.api.urls")),
    path("api/browser-testing/", include("modules.browser_testing.api.urls")),
    path("api/executions/", include("modules.test_execution.api.urls")),
    path("api/monitoring/", include("modules.monitoring.api.urls")),
    path("api/reports/", include("modules.reports.api.urls")),
    path("api/notifications/", include("modules.notifications.api.urls")),
    path("api/audit-logs/", include("modules.audit_logs.api.urls")),
    path("api/configuration/", include("modules.configuration.api.urls")),
    path("api/", include("modules.core.api.urls")),
]

if settings.DEBUG:  # dev only: serve uploaded media (screenshots, run artifacts)
    urlpatterns += [path("media/<path:path>", serve, {"document_root": settings.MEDIA_ROOT})]
