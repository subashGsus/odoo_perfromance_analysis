"""Effective platform configuration snapshot for the settings page/API.

Values come from environment variables (single source of truth, see
.env.example + odoo_connection/). Secrets are never included.
"""
from django.conf import settings


def get_settings_snapshot():
    odoo = settings.ODOO_SETTINGS
    limits = dict(settings.PLATFORM_LIMITS)
    return {
        "debug": settings.DEBUG,
        "celery_always_eager": settings.CELERY_TASK_ALWAYS_EAGER,
        "limits": limits,
        "odoo_connection_defaults": {
            "base_url": odoo.base_url,
            "db_name": odoo.db_name or "(not set)",
            "default_auth_type": odoo.default_auth_type,
            "connect_timeout_seconds": odoo.connect_timeout_seconds,
            "read_timeout_seconds": odoo.read_timeout_seconds,
            "verify_tls": odoo.verify_tls,
            "note": "Edit .env + restart to change; per-environment values live in the DB (Environments).",
        },
        "encryption_configured": bool(settings.ENCRYPTION_KEY),
        "email_backend": settings.EMAIL_BACKEND,
        "time_zone": settings.TIME_ZONE,
    }
