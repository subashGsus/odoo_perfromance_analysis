"""Read-side queries for environments."""
from modules.core.utils import apply_ordering, apply_search

from .models import OdooEnvironment


def list_environments(search="", env_type="", is_active=None):
    qs = OdooEnvironment.objects.all()
    qs = apply_search(qs, ["name", "project", "base_url", "db_name"], search)
    if env_type:
        qs = qs.filter(env_type=env_type)
    if is_active is not None:
        qs = qs.filter(is_active=is_active)
    return apply_ordering(qs, ["name", "env_type", "created_at"], "-name", "name")


def get_environment(pk):
    return OdooEnvironment.objects.filter(pk=pk).first()
