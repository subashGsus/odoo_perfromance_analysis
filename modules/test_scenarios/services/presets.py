"""Shipped scenario presets (prompt §12). Endpoint steps resolve by (path, method)
in the seed command; unresolved steps fall back to custom_path so definitions
stay executable after registry seeding.

Payload placeholders (substituted per VU in Stage 5):
{{employee_code}} {{password}} {{date}} {{leave_type_id}} {{expense_category_id}} {{month}} {{year}}
"""
LOGIN = "/api/v1/hrms/auth/login"
LOGOUT = "/api/v1/hrms/auth/logout"

PRESETS = [
    {
        "name": "HRMS Employee Daily Usage",
        "module": "HRMS", "execution_type": "sequential",
        "description": "Login once, read profile/attendance/leave balance/payslips, logout. The Stage-5 pilot read flow.",
        "steps": [
            {"step_name": "Login", "path": LOGIN, "method": "POST",
             "payload": {"employee_code": "{{employee_code}}", "password": "{{password}}"}},
            {"step_name": "My profile", "path": "/api/v1/hrms/auth/me", "method": "GET"},
            {"step_name": "Attendance history", "path": "/api/v1/hrms/attendance", "method": "GET",
             "query": {"month": "{{month}}", "year": "{{year}}"}},
            {"step_name": "Leave balance", "path": "/api/v1/hrms/leaves/balance", "method": "GET"},
            {"step_name": "Payslips", "path": "/api/v1/hrms/payslips", "method": "GET"},
            {"step_name": "Logout", "path": LOGOUT, "method": "POST", "payload": {}},
        ],
    },
    {
        "name": "HRMS Apply Flow",
        "module": "HRMS", "execution_type": "sequential",
        "description": "Login, apply leave/permission/OD/expense (LOADTEST-tagged), verify via status lists, logout. Stage-5 pilot write flow (local/test DB).",
        "steps": [
            {"step_name": "Login", "path": LOGIN, "method": "POST",
             "payload": {"employee_code": "{{employee_code}}", "password": "{{password}}"}},
            {"step_name": "Apply leave", "path": "/api/v1/hrms/leaves/apply", "method": "POST",
             "payload": {"leave_type_id": "{{leave_type_id}}", "date_from": "{{date}}",
                         "date_to": "{{date}}", "reason": "LOADTEST leave"}},
            {"step_name": "Apply permission", "path": "/api/v1/hrms/permissions/apply", "method": "POST",
             "payload": {"date": "{{date}}", "start_time": 10.5, "expected_return": 15.5,
                         "reason": "LOADTEST permission"}},
            {"step_name": "Apply OD", "path": "/api/v1/hrms/onduty/apply", "method": "POST",
             "payload": {"date": "{{date}}", "destination": "Client Site", "purpose": "LOADTEST visit"}},
            {"step_name": "Apply expense", "path": "/api/v1/hrms/expenses/apply", "method": "POST",
             "payload": {"description": "LOADTEST expense", "date": "{{date}}",
                         "category_id": "{{expense_category_id}}", "amount": 100}},
            {"step_name": "Check leaves", "path": "/api/v1/hrms/leaves", "method": "GET"},
            {"step_name": "Check expenses", "path": "/api/v1/hrms/expenses", "method": "GET"},
            {"step_name": "Logout", "path": LOGOUT, "method": "POST", "payload": {}},
        ],
    },
    {
        "name": "Manufacturing Daily Usage",
        "module": "Manufacturing", "execution_type": "sequential",
        "description": "READ-ONLY manufacturing flow via Odoo web session: login, dashboard, production orders, BOMs, logout. Never creates/modifies production records (Stage-5b).",
        "steps": [
            {"step_name": "Web login", "custom_path": "/web/login", "method": "POST", "payload": {}},
            {"step_name": "Web dashboard", "custom_path": "/web", "method": "GET"},
            {"step_name": "Production orders (read)",
             "custom_path": "/web/dataset/call_kw/mrp.production/search_read", "method": "POST",
             "payload": {"args": [[["state", "in", ["draft", "confirmed", "progress"]]]],
                         "kwargs": {"fields": ["id", "name", "state"], "limit": 10}}},
            {"step_name": "Work orders (read)",
             "custom_path": "/web/dataset/call_kw/mrp.workorder/search_read", "method": "POST",
             "payload": {"args": [[["state", "not in", ["done", "cancel"]]]],
                         "kwargs": {"fields": ["id", "name", "state"], "limit": 10}}},
            {"step_name": "BOMs (read)",
             "custom_path": "/web/dataset/call_kw/mrp.bom/search_read", "method": "POST",
             "payload": {"args": [[]], "kwargs": {"fields": ["id", "product_tmpl_id"], "limit": 10}}},
            {"step_name": "Components availability (read)",
             "custom_path": "/web/dataset/call_kw/mrp.production/get_available_components", "method": "POST",
             "payload": {"args": [[["id", "=", 1]]], "kwargs": {}}},
            {"step_name": "Logout", "custom_path": "/web/session/logout", "method": "GET"},
        ],
    },
]
