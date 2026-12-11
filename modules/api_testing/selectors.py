"""Read-side queries for API test cases."""
from modules.core.utils import apply_ordering, apply_search

from .models import APITestCase


def list_test_cases(environment_id=None, search="", is_active=None):
    qs = APITestCase.objects.select_related("environment", "endpoint", "test_user").all()
    if environment_id:
        qs = qs.filter(environment_id=environment_id)
    if is_active is not None:
        qs = qs.filter(is_active=is_active)
    qs = apply_search(qs, ["name", "endpoint__path"], search)
    return apply_ordering(qs, ["name", "created_at"], "name", "name")
