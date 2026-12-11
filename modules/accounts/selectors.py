"""Read-side queries for accounts (kept out of views)."""
from django.contrib.auth import get_user_model

from modules.core.utils import apply_ordering, apply_search

from .models import Role

User = get_user_model()


def list_users(search="", ordering="-date_joined"):
    qs = User.objects.select_related("role").all()
    qs = apply_search(qs, ["username", "email", "first_name", "last_name"], search)
    return apply_ordering(qs, ["username", "date_joined", "email"], ordering, "-date_joined")


def list_roles_with_permissions():
    return Role.objects.prefetch_related("permissions").order_by("name")
