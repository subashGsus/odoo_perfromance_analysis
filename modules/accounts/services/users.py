"""Platform-user business logic (views stay thin; rules live here, tested in Stage 2)."""
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from modules.audit_logs.services.audit import record_audit

User = get_user_model()


class UserAdminError(ValidationError):
    pass


def create_platform_user(actor, *, username, password, role, email="", first_name="",
                         last_name="", phone="", request=None):
    if User.objects.filter(username=username).exists():
        raise UserAdminError({"username": ["A user with this username already exists."]})
    user = User.objects.create_user(
        username=username, password=password, email=email,
        first_name=first_name, last_name=last_name, role=role, phone=phone,
    )
    record_audit(actor, "user.created", "accounts.ApplicationUser", user.pk,
                 f"Created platform user '{username}' with role {role.name if role else '-'}",
                 request=request)
    return user


def update_platform_user(actor, target, *, username, role=None, email="", first_name="",
                         last_name="", phone="", password=None, request=None):
    """Edit an existing platform user: login username, profile, role and
    (optionally) a new password. ``password=None``/empty keeps the current
    password. Guards mirror toggle_user_active: a non-superuser cannot edit
    a superuser account, and the username must stay unique."""
    if target.is_superuser and not actor.is_superuser:
        raise UserAdminError("Only a superuser can edit a superuser account.")
    if User.objects.filter(username=username).exclude(pk=target.pk).exists():
        raise UserAdminError({"username": ["A user with this username already exists."]})
    if password:
        candidate = User(username=username, email=email,
                         first_name=first_name, last_name=last_name)
        try:
            validate_password(password, user=candidate)
        except ValidationError as exc:
            raise UserAdminError({"password1": list(exc.messages)}) from exc

    # DB value, not target.username: a ModelForm may already have mutated
    # the in-memory instance with the new username before we are called.
    old_username = (User.objects.filter(pk=target.pk)
                    .values_list("username", flat=True).first() or target.username)
    target.username = username
    target.email = email
    target.first_name = first_name
    target.last_name = last_name
    target.phone = phone
    if role is not None:
        target.role = role
    password_changed = bool(password)
    if password_changed:
        target.set_password(password)
        target.must_change_password = False
    update_fields = ["username", "email", "first_name", "last_name", "phone"]
    if role is not None:
        update_fields.append("role")
    if password_changed:
        update_fields += ["password", "must_change_password"]
    target.save(update_fields=update_fields)
    record_audit(actor, "user.updated", "accounts.ApplicationUser", target.pk,
                 f"Updated platform user '{old_username}'"
                 f"{' (username changed)' if username != old_username else ''}"
                 f"{' (password changed)' if password_changed else ''}",
                 metadata={"old_username": old_username, "new_username": username,
                           "password_changed": password_changed},
                 request=request)
    return target


def toggle_user_active(actor, target, request=None):
    """Activate/deactivate a platform user. Guards: cannot deactivate yourself,
    cannot deactivate a Super Admin account unless you are one, cannot deactivate
    the last active superuser."""
    if actor.pk == target.pk and target.is_active:
        raise UserAdminError("You cannot deactivate your own account.")
    if target.is_superuser and not actor.is_superuser:
        raise UserAdminError("Only a superuser can deactivate a superuser account.")
    if target.is_active and target.is_superuser:
        active_supers = User.objects.filter(is_superuser=True, is_active=True).count()
        if active_supers <= 1:
            raise UserAdminError("Cannot deactivate the last active superuser.")
    target.is_active = not target.is_active
    target.save(update_fields=["is_active"])
    record_audit(actor, "user.toggled_active", "accounts.ApplicationUser", target.pk,
                 f"{'Activated' if target.is_active else 'Deactivated'} user '{target.username}'",
                 metadata={"is_active": target.is_active}, request=request)
    return target
