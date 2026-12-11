"""Project package. Importing the Celery app here makes it available
to workers started as ``celery -A config`` (standard Django+Celery setup)."""
from .celery import app as celery_app

__all__ = ["celery_app"]
