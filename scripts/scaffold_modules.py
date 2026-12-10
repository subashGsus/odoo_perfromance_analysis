#!/usr/bin/env python3
"""Generate the empty per-module skeleton (Stage 2).

Creates modules/<name>/ with the standard layout from the architecture doc.
Run once; refuses to overwrite any existing file. Real code is written per-stage
into these files — nothing here is wired into URLs until its stage lands.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULES = {
    "core": "Core",
    "accounts": "Accounts",
    "dashboard": "Dashboard",
    "odoo_connections": "Odoo Connections",
    "environments": "Environments",
    "test_users": "Test Users",
    "user_groups": "User Groups",
    "api_registry": "API Registry",
    "api_testing": "API Testing",
    "test_scenarios": "Test Scenarios",
    "manufacturing": "Manufacturing",
    "hrms": "HRMS",
    "load_testing": "Load Testing",
    "browser_testing": "Browser Testing",
    "test_execution": "Test Execution",
    "monitoring": "Monitoring",
    "reports": "Reports",
    "notifications": "Notifications",
    "audit_logs": "Audit Logs",
    "configuration": "Configuration",
}

FILES = {
    "__init__.py": "",
    "apps.py": '''from django.apps import AppConfig\n\n\nclass {cls}Config(AppConfig):\n    default_auto_field = "django.db.models.BigAutoField"\n    name = "modules.{mod}"\n    verbose_name = "{verbose}"\n''',
    "models.py": '"""Models for the `{mod}` module are added in its build stage (see docs/01_ARCHITECTURE.md)."""\n',
    "serializers.py": '"""Serializers are added with the module\'s models (Stage plan in docs/01_ARCHITECTURE.md)."""\n',
    "urls.py": '"""Page URLs land with the module\'s pages (each stage wires its own prefix)."""\nfrom django.urls import path\n\nurlpatterns = []\n',
    "admin.py": '"""Django-admin registration (if needed) is added per-module in its stage."""\n',
    "filters.py": '"""django-filter FilterSets are added with the module\'s list APIs."""\n',
    "permissions.py": '"""Module permission classes are added with its APIs (core provides the base check)."""\n',
    "tasks.py": '"""Celery tasks are added with the module\'s services."""\n',
    "selectors.py": '"""Read/query selectors are added with the module\'s models."""\n',
    "services/__init__.py": "",
    "api/__init__.py": "",
    "api/views.py": '"""APIView classes for `{mod}` are added in its build stage (APIViews only — no ViewSets)."""\n',
    "api/urls.py": '"""API URLs are wired in config/urls.py only when the module\'s APIs land."""\nfrom django.urls import path\n\nurlpatterns = []\n',
    "views/__init__.py": "",
    "views/pages.py": '"""TemplateViews for `{mod}` pages are added in its build stage."""\n',
    "tests/__init__.py": "",
    "migrations/__init__.py": "",
}


def main():
    created = skipped = 0
    for mod, verbose in MODULES.items():
        cls = "".join(part.capitalize() for part in mod.split("_"))
        for rel, template in FILES.items():
            target = ROOT / "modules" / mod / rel
            if target.exists():
                skipped += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            content = template.replace("{cls}", cls).replace("{mod}", mod).replace("{verbose}", verbose)
            target.write_text(content, encoding="utf-8")
            created += 1
    print(f"created={created} skipped_existing={skipped} modules={len(MODULES)}")


if __name__ == "__main__":
    main()
