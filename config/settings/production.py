"""Production settings (Ubuntu server, Stage 8 deployment guide).

Requires real secrets in .env: DJANGO_SECRET_KEY, ENCRYPTION_KEY,
POSTGRES_PASSWORD. Redis broker mandatory (eager off). Secure cookies on.
"""
from .base import *  # noqa: F403,F401

DEBUG = False
CELERY_TASK_ALWAYS_EAGER = False

if not SECRET_KEY:  # noqa: F405
    raise RuntimeError("DJANGO_SECRET_KEY must be set in production .env")
if not ENCRYPTION_KEY:  # noqa: F405
    raise RuntimeError("ENCRYPTION_KEY must be set in production .env")

SESSION_COOKIE_SECURE = env_bool("SESSION_COOKIE_SECURE", True)
CSRF_COOKIE_SECURE = env_bool("SESSION_COOKIE_SECURE", True)
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", 31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True

LOGGING["root"]["level"] = "WARNING"  # noqa: F405
LOGGING["handlers"]["file"] = {  # noqa: F405
    "class": "logging.handlers.RotatingFileHandler",
    "filename": str(BASE_DIR / "logs" / "platform.log"),  # noqa: F405
    "maxBytes": 5 * 1024 * 1024,
    "backupCount": 5,
    "formatter": "simple",
}
LOGGING["root"]["handlers"] = ["console", "file"]  # noqa: F405
