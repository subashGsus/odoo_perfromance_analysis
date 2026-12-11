"""Read-side queries for scenarios."""
from django.db.models import Count

from modules.core.utils import apply_ordering, apply_search

from .models import TestScenario


def list_scenarios(environment_id=None, module="", search="", is_active=None):
    qs = TestScenario.objects.select_related("environment").annotate(
        step_count=Count("steps", distinct=True))
    if environment_id:
        qs = qs.filter(environment_id=environment_id)
    if module:
        qs = qs.filter(module=module)
    if is_active is not None:
        qs = qs.filter(is_active=is_active)
    qs = apply_search(qs, ["name", "description"], search)
    return apply_ordering(qs, ["name", "created_at"], "name", "name")
