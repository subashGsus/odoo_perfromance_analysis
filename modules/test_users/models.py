"""Test users = virtual-user identities (N VUs need N DISTINCT identities).

Passwords are per-employee (HR file: ANM001..ANM300 each has a different App
Password) and stored ONLY Fernet-encrypted with a masked fingerprint.
"""
from django.db import models

from modules.core.models import SoftDeleteModel
from modules.environments.models import OdooEnvironment
from modules.odoo_connections.models import AuthenticationType


class TestUserRole(models.TextChoices):
    EMPLOYEE = "Employee", "Employee"
    HR = "HR", "HR"
    HR_MANAGER = "HR Manager", "HR Manager"
    MANAGER = "Manager", "Manager"
    MANUFACTURING_USER = "Manufacturing User", "Manufacturing User"
    MANUFACTURING_MANAGER = "Manufacturing Manager", "Manufacturing Manager"
    INVENTORY = "Inventory", "Inventory"
    PURCHASE = "Purchase", "Purchase"
    SALES = "Sales", "Sales"
    ADMINISTRATOR = "Administrator", "Administrator"


class TestUser(SoftDeleteModel):
    environment = models.ForeignKey(OdooEnvironment, on_delete=models.PROTECT,
                                    related_name="test_users", db_index=True)
    employee_code = models.CharField(max_length=100, db_index=True)
    odoo_record_id = models.CharField(max_length=100, blank=True,
                                      help_text="Odoo hr.employee/res.users record id if known (hint only; code is the key).")
    username = models.CharField(max_length=150, blank=True, help_text="Odoo login (web_session/json2 auth).")
    name = models.CharField(max_length=200, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    role = models.CharField(max_length=60, choices=TestUserRole.choices,
                            default=TestUserRole.EMPLOYEE, db_index=True)
    department = models.CharField(max_length=150, blank=True)
    company = models.CharField(max_length=150, blank=True)
    branch = models.CharField(max_length=150, blank=True)
    category = models.CharField(max_length=100, blank=True)
    auth_type = models.CharField(max_length=50, choices=AuthenticationType.choices,
                                 default=AuthenticationType.EMPLOYEE_TOKEN, db_index=True)
    credential_encrypted = models.TextField(blank=True)
    credential_fingerprint = models.CharField(max_length=32, blank=True)
    external_status = models.CharField(max_length=50, blank=True)
    source_file = models.CharField(max_length=500, blank=True)
    import_batch = models.CharField(max_length=64, blank=True, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    # Interactive console session (per environment's Odoo): only logged-in
    # employees may apply expense/leave/permission/OD from the console.
    session_status = models.CharField(max_length=20, choices=[
        ("logged_out", "Logged Out"), ("logged_in", "Logged In")],
        default="logged_out", db_index=True)
    session_token_encrypted = models.TextField(blank=True,
                                               help_text="Encrypted Odoo token/cookies blob; never displayed.")
    session_started_at = models.DateTimeField(null=True, blank=True)
    session_expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["employee_code"]
        constraints = [models.UniqueConstraint(fields=["environment", "employee_code"],
                                               condition=models.Q(is_deleted=False),
                                               name="unique_active_testuser_per_env_code")]
        indexes = [models.Index(fields=["environment", "is_active", "employee_code"])]

    def __str__(self):
        return f"{self.employee_code} ({self.environment.name})"

    @property
    def credential_set(self):
        return bool(self.credential_encrypted)
