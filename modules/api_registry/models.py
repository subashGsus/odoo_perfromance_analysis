"""API registry: every Odoo endpoint the platform is allowed to test.

Safety invariant: execution (Stage 4 API tests / Stage 5 load) may only call
endpoints that are active here AND referenced by an approved test case /
scenario step with valid payloads. Discovery creates INACTIVE drafts.
"""
from django.db import models

from modules.core.models import SoftDeleteModel
from modules.environments.models import OdooEnvironment

CATEGORIES = [
    "Auth", "Employee", "Attendance", "Leave", "Permission", "OD", "Expense",
    "Payroll", "Manufacturing", "Inventory", "Purchase", "Sales", "Quality",
    "Maintenance", "Custom",
]

METHODS = ["GET", "POST", "PATCH", "PUT", "DELETE"]


class APIEndpoint(SoftDeleteModel):
    environment = models.ForeignKey(OdooEnvironment, null=True, blank=True,
                                    on_delete=models.CASCADE, related_name="api_endpoints",
                                    help_text="Blank = global template usable in any environment.")
    name = models.CharField(max_length=200, db_index=True)
    module = models.CharField(max_length=60, choices=[(c, c) for c in CATEGORIES],
                              default="Custom", db_index=True)
    path = models.CharField(max_length=500, db_index=True)
    method = models.CharField(max_length=10, choices=[(m, m) for m in METHODS], default="GET")
    auth_method = models.CharField(max_length=50, default="employee_token",
                                   help_text="employee_token | web_session | json2 | custom_api | none")
    headers = models.JSONField(default=dict, blank=True)
    query_params = models.JSONField(default=dict, blank=True)
    request_body = models.JSONField(default=dict, blank=True,
                                    help_text="Example/template payload; {{placeholders}} substituted per user at run time.")
    expected_response = models.JSONField(default=dict, blank=True)
    expected_status = models.IntegerField(default=200)
    timeout_seconds = models.FloatField(default=10.0)
    allowed_roles = models.JSONField(default=list, blank=True,
                                     help_text="TestUser roles allowed to call this (empty = all).")
    description = models.TextField(blank=True)
    source = models.CharField(max_length=50, default="manual", db_index=True,
                              help_text="manual | seed | discovery-static | discovery-openapi | import")
    is_active = models.BooleanField(default=True, db_index=True)
    requires_odoo_deployment = models.BooleanField(default=False,
                                                   help_text="Endpoint needs the Stage-4 Odoo file deployed first (expense APIs).")

    class Meta:
        ordering = ["module", "name"]
        indexes = [models.Index(fields=["environment", "module", "method"])]

    def __str__(self):
        return f"{self.method} {self.path} ({self.name})"
