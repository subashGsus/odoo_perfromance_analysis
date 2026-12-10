"""Seed/update permission catalog + the 5 platform roles (idempotent).

Usage: python manage.py seed_roles
Re-running syncs role permission sets to permissions_catalog.ROLE_DEFINITIONS.
"""
from django.core.management.base import BaseCommand

from modules.accounts.models import Permission, Role
from modules.accounts.permissions_catalog import PERMISSIONS, ROLE_DEFINITIONS


class Command(BaseCommand):
    help = "Seed permission catalog and platform roles (idempotent)."

    def handle(self, *args, **options):
        perm_objs = {}
        for codename, label in PERMISSIONS:
            perm, _ = Permission.objects.update_or_create(
                codename=codename, defaults={"label": label})
            perm_objs[codename] = perm

        for slug, definition in ROLE_DEFINITIONS.items():
            role, _ = Role.objects.update_or_create(
                slug=slug,
                defaults={"name": definition["name"],
                          "description": definition["description"],
                          "is_system": True},
            )
            if definition["permissions"] == "all":
                wanted_codenames = [c for c, _label in PERMISSIONS]
            else:
                wanted_codenames = definition["permissions"]
            wanted_ids = [perm_objs[c].pk for c in wanted_codenames]
            role.permissions.set(wanted_ids)

        self.stdout.write(self.style.SUCCESS(
            f"Seeded {len(PERMISSIONS)} permissions and {len(ROLE_DEFINITIONS)} roles."))
