"""Development settings (local Windows workstation).

Local-dev choices (Stage 1 decisions): DEBUG on, Celery eager (no Redis on
Windows — D7), console email backend. Production overrides in production.py.
"""
from .base import *  # noqa: F403,F401

DEBUG = env_bool("DJANGO_DEBUG", True)
SECRET_KEY = SECRET_KEY or "dev-only-insecure-key-change-in-env"  # noqa: F405
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", True)
