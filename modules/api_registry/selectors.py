"""Read-side queries for the API registry."""
from modules.core.utils import apply_ordering, apply_search

from .models import APIEndpoint


def list_endpoints(environment_id=None, module="", method="", source="", is_active=None, search=""):
    qs = APIEndpoint.objects.select_related("environment").all()
    if environment_id:
        qs = qs.filter(environment_id=environment_id)
    if module:
        qs = qs.filter(module=module)
    if method:
        qs = qs.filter(method=method.upper())
    if source:
        qs = qs.filter(source=source)
    if is_active is not None:
        qs = qs.filter(is_active=is_active)
    qs = apply_search(qs, ["name", "path"], search)
    return apply_ordering(qs, ["name", "path", "module", "created_at"], "name", "name")
