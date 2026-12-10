"""Platform users, roles and permissions.

Roles (seeded by `seed_roles`): Super Admin, Admin, Performance Testing
Manager, Testing Engineer, Report Viewer. Permission codenames are
``<module>.<action>`` (e.g. ``executions.run``); checks go through
ApplicationUser.has_platform_permission() in templates, page views and
DRF permission classes alike.
"""
import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models

from modules.core.models import TimeStampedUUIDModel


class Permission(TimeStampedUUIDModel):
    codename = models.CharField(max_length=120, unique=True)  # e.g. accounts.manage_users
    label = models.CharField(max_length=200)

    class Meta:
        ordering = ["codename"]

    def __str__(self):
        return self.codename

    @property
    def module(self):
        return self.codename.split(".")[0]


class Role(TimeStampedUUIDModel):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_system = models.BooleanField(default=True)  # seeded roles cannot be deleted via UI
    permissions = models.ManyToManyField(Permission, related_name="roles", blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ApplicationUser(AbstractUser):
    # UUID PK per platform standard (overrides AbstractUser's int PK — safe pre-production)
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    role = models.ForeignKey(Role, null=True, blank=True, on_delete=models.PROTECT, related_name="users")
    phone = models.CharField(max_length=40, blank=True)
    must_change_password = models.BooleanField(default=False)

    class Meta:
        ordering = ["username"]

    def __str__(self):
        return self.username

    @property
    def permission_codenames(self):
        if not self.role_id:
            return set()
        return set(self.role.permissions.values_list("codename", flat=True))

    def has_platform_permission(self, codename):
        """Single source of truth for platform authorization."""
        if not self.is_authenticated:
            return False
        if self.is_superuser:
            return True
        if codename is None:
            return True
        if self.role_id and self.role.slug == "super_admin":
            return True
        return codename in self.permission_codenames
