"""Small shared queryset helpers (search / safe ordering) for list pages+APIs."""
from django.db.models import Q


def apply_search(queryset, search_fields, query):
    if not query or not search_fields:
        return queryset
    condition = Q()
    for field in search_fields:
        condition |= Q(**{f"{field}__icontains": query})
    return queryset.filter(condition)


def apply_ordering(queryset, allowed_fields, requested, default):
    """Only allow-listed fields may be sorted via ?ordering= (safe against injection)."""
    if requested and requested.lstrip("-") in allowed_fields:
        return queryset.order_by(requested)
    return queryset.order_by(*default) if isinstance(default, (list, tuple)) else queryset.order_by(default)
