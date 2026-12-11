"""Read-side queries for user groups (with member counts)."""
from django.db.models import Count, Q

from modules.core.utils import apply_search

from .models import TestUserGroup


def list_groups(environment_id=None, search=""):
    qs = TestUserGroup.objects.select_related("environment").annotate(
        user_count=Count("users", distinct=True),
        active_user_count=Count("users", filter=Q(users__is_active=True, users__is_deleted=False), distinct=True),
    )
    if environment_id:
        qs = qs.filter(environment_id=environment_id)
    return apply_search(qs, ["name", "description"], search).order_by("name")
