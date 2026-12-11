"""Read-side queries for test configurations."""
from modules.core.utils import apply_ordering, apply_search

from .models import TestConfiguration


def list_configurations(environment_id=None, search=""):
    qs = TestConfiguration.objects.select_related("environment", "scenario").prefetch_related("user_groups")
    if environment_id:
        qs = qs.filter(environment_id=environment_id)
    qs = apply_search(qs, ["name"], search)
    return apply_ordering(qs, ["name", "created_at"], "-created_at", "-created_at")
