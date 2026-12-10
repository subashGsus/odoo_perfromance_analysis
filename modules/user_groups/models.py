"""User groups: named selections of test users (a test may combine groups).

Execution allocates DISTINCT identities from the union of selected groups —
a user appearing in two selected groups is still only allocated once per run.
"""
from django.db import models

from modules.core.models import SoftDeleteModel
from modules.environments.models import OdooEnvironment
from modules.test_users.models import TestUser


class TestUserGroup(SoftDeleteModel):
    environment = models.ForeignKey(OdooEnvironment, on_delete=models.PROTECT,
                                    related_name="user_groups", db_index=True)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    modules = models.CharField(max_length=500, blank=True,
                               help_text="Comma-separated target modules, e.g. HRMS, Manufacturing.")
    is_active = models.BooleanField(default=True, db_index=True)
    users = models.ManyToManyField(TestUser, related_name="test_groups", blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["environment", "name"],
                                               condition=models.Q(is_deleted=False),
                                               name="unique_group_per_env_name")]

    def __str__(self):
        return f"{self.name} ({self.environment.name})"

    @property
    def active_users(self):
        return self.users.filter(is_active=True, is_deleted=False)
