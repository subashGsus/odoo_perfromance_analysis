"""Celery application.

Local Windows dev runs eager (CELERY_TASK_ALWAYS_EAGER=true, decision D7);
production Ubuntu uses the Redis broker from .env. Same task code either way.
"""
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

app = Celery("odoo_perf")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
