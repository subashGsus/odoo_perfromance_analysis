"""Permission catalog + role definitions (single source; `seed_roles` syncs DB).

Codename scheme: ``<module>.<action>``. Keep this list aligned with the
stage plan — later stages add codenames here (e.g. browser.run already
reserved) and extend role assignments deliberately.
"""

# (codename, label)
PERMISSIONS = [
    ("dashboard.view", "View dashboard"),
    ("accounts.manage_users", "Create/manage platform users"),
    ("accounts.manage_roles", "View/manage roles & permission matrix"),
    ("environments.view", "View Odoo environments"),
    ("environments.manage", "Create/edit Odoo environments & connections"),
    ("environments.test_connection", "Run connection tests (real auth probe)"),
    ("connections.manage", "Create/edit Odoo connections & auth configurations"),
    ("test_users.view", "View test users & groups"),
    ("test_users.manage", "Create/edit test users & groups"),
    ("test_users.import", "Import test users (Excel/CSV) & seed"),
    ("api_registry.view", "View API registry"),
    ("api_registry.manage", "Create/edit/discover API endpoints"),
    ("api_testing.run", "Run single/bulk API tests"),
    ("scenarios.view", "View test scenarios"),
    ("scenarios.manage", "Create/edit test scenarios"),
    ("executions.view", "View executions & results"),
    ("executions.create", "Create test configurations/executions"),
    ("executions.run", "Start executions (Locust/browser)"),
    ("executions.stop", "Stop running executions"),
    ("monitoring.view", "View live monitoring & bottleneck analysis"),
    ("reports.view", "View reports list & comparisons"),
    ("reports.generate", "Generate PDF/Excel/CSV reports"),
    ("reports.download", "Download PDF/Excel/CSV reports"),
    ("browser.run", "Run Playwright browser samples"),
    ("settings.manage", "Manage platform settings & limits"),
    ("audit.view", "View audit logs"),
]

ALL = [c for c, _ in PERMISSIONS]

ROLE_DEFINITIONS = {
    "super_admin": {
        "name": "Super Admin",
        "description": "Full access including roles, users and platform settings.",
        "permissions": "all",
    },
    "admin": {
        "name": "Admin",
        "description": "Day-to-day platform administration (users, environments, tests); role matrix is Super-Admin-only.",
        "permissions": [p for p in ALL if p not in ("accounts.manage_roles", "settings.manage")],  # admin incl. connections.manage
    },
    "pt_manager": {
        "name": "Performance Testing Manager",
        "description": "Owns testing programme: users/groups, scenarios, executions, reports. No platform user/role/settings admin.",
        "permissions": [
            "dashboard.view", "environments.view", "environments.manage", "environments.test_connection",
            "connections.manage",
            "test_users.view", "test_users.manage", "test_users.import",
            "api_registry.view", "api_registry.manage", "api_testing.run",
            "scenarios.view", "scenarios.manage", "executions.view", "executions.create",
            "executions.run", "executions.stop", "monitoring.view",
            "reports.view", "reports.generate", "reports.download", "browser.run", "audit.view",
        ],
    },
    "testing_engineer": {
        "name": "Testing Engineer",
        "description": "Primary operator: builds/runs tests, imports test users, downloads reports. Cannot manage environments or platform users.",
        "permissions": [
            "dashboard.view", "environments.view", "environments.test_connection",
            "test_users.view", "test_users.manage", "test_users.import",
            "api_registry.view", "api_registry.manage", "api_testing.run",
            "scenarios.view", "scenarios.manage", "executions.view", "executions.create",
            "executions.run", "executions.stop", "monitoring.view",
            "reports.view", "reports.generate", "reports.download", "browser.run",
        ],
    },
    "report_viewer": {
        "name": "Report Viewer",
        "description": "Read-only: dashboard, executions, monitoring and report downloads.",
        "permissions": [
            "dashboard.view", "environments.view", "test_users.view",
            "api_registry.view", "scenarios.view", "executions.view", "monitoring.view",
            "reports.view", "reports.download",
        ],
    },
}
