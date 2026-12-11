"""User-group business logic (env-consistency validation lives here)."""
from django.core.exceptions import ValidationError
from django.db import transaction

from modules.audit_logs.services.audit import record_audit
from modules.test_users.models import TestUser
from modules.user_groups.models import TestUserGroup


def _validated_users(environment, user_ids):
    ids = list(dict.fromkeys(str(i) for i in (user_ids or [])))  # de-dupe, keep order
    if not ids:
        return TestUser.objects.none()
    users = list(TestUser.objects.filter(pk__in=ids, is_deleted=False))
    found = {str(u.pk) for u in users}
    missing = [i for i in ids if i not in found]
    if missing:
        raise ValidationError({"user_ids": [f"Unknown test user(s): {', '.join(missing)}"]})
    wrong_env = [u.employee_code for u in users if u.environment_id != environment.pk]
    if wrong_env:
        raise ValidationError(
            {"user_ids": [f"Users belong to another environment: {', '.join(wrong_env)}"]})
    return users


@transaction.atomic
def create_group(actor, environment, *, name, description="", modules="", is_active=True,
                 user_ids=None, request=None):
    if TestUserGroup.objects.filter(environment=environment, name__iexact=name, is_deleted=False).exists():
        raise ValidationError({"name": ["A group with this name already exists in this environment."]})
    users = _validated_users(environment, user_ids)
    group = TestUserGroup.objects.create(
        environment=environment, name=name, description=description,
        modules=modules, is_active=is_active)
    if users:
        group.users.set(users)
    record_audit(actor, "user_group.created", "user_groups.TestUserGroup", group.pk,
                 f"Created group '{name}' with {len(users)} user(s)", request=request)
    return group


@transaction.atomic
def update_group(actor, group, *, data, request=None):
    for field in ("name", "description", "modules", "is_active"):
        if field in data:
            setattr(group, field, data[field])
    group.save()
    record_audit(actor, "user_group.updated", "user_groups.TestUserGroup", group.pk,
                 f"Updated group '{group.name}'", request=request)
    return group


@transaction.atomic
def set_group_members(actor, group, user_ids, request=None):
    users = _validated_users(group.environment, user_ids)
    group.users.set(users)
    record_audit(actor, "user_group.members_updated", "user_groups.TestUserGroup", group.pk,
                 f"Group '{group.name}' members set to {len(users)} user(s)", request=request)
    return group
