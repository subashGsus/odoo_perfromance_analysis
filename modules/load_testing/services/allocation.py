"""Identity allocation: N VUs = N distinct test users (never shared, never reused).

Deterministic order (by employee_code) so pilot runs are reproducible.
"""
from django.core.exceptions import ValidationError

from modules.test_users.models import TestUser


def allocated_pool(configuration):
    """Union of active users across the configuration's groups, in one environment."""
    group_ids = list(configuration.user_groups.values_list("pk", flat=True))
    if not group_ids:
        raise ValidationError({"user_groups": ["Select at least one user group."]})
    return list(
        TestUser.objects.filter(
            test_groups__in=group_ids, environment=configuration.environment,
            is_active=True, is_deleted=False,
        ).distinct().order_by("employee_code")
    )


def allocate_users(configuration):
    pool = allocated_pool(configuration)
    wanted = int(configuration.user_count)
    if len(pool) < wanted:
        raise ValidationError({
            "user_count": [f"Requested {wanted} virtual users but the selected groups provide "
                           f"only {len(pool)} distinct active test users in this environment. "
                           "Add more users/groups — identities are never reused."]})
    return pool[:wanted]
