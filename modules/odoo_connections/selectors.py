"""Read-side queries for connections/configurations."""
from modules.core.utils import apply_search

from .models import AuthenticationConfiguration, OdooConnection


def list_connections(environment_id=None, search=""):
    qs = OdooConnection.objects.select_related("environment", "auth_config").all()
    if environment_id:
        qs = qs.filter(environment_id=environment_id)
    return apply_search(qs, ["name", "probe_username"], search).order_by("environment__name", "name")


def list_auth_configurations(environment_id=None):
    qs = AuthenticationConfiguration.objects.select_related("environment").all()
    if environment_id:
        qs = qs.filter(environment_id=environment_id)
    return qs.order_by("environment__name", "auth_type")
