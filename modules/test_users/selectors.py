"""Read-side queries for test users."""
from modules.core.utils import apply_ordering, apply_search

from .models import TestUser


def list_test_users(environment_id=None, search="", role="", is_active=None, ordering="employee_code"):
    qs = TestUser.objects.select_related("environment").all()
    if environment_id:
        qs = qs.filter(environment_id=environment_id)
    if role:
        qs = qs.filter(role=role)
    if is_active is not None:
        qs = qs.filter(is_active=is_active)
    qs = apply_search(qs, ["employee_code", "name", "email", "username", "department"], search)
    return apply_ordering(qs, ["employee_code", "name", "role", "created_at"], ordering, "employee_code")
