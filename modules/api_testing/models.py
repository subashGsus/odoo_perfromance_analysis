"""API test cases: approved definitions binding a registry endpoint to a run.

Safety: only active registry endpoints with an approved test case may execute
here (Stage 5 load scenarios bind endpoints the same way).
"""
from django.db import models

from modules.api_registry.models import APIEndpoint
from modules.core.models import SoftDeleteModel
from modules.environments.models import OdooEnvironment
from modules.test_users.models import TestUser


class APITestCase(SoftDeleteModel):
    name = models.CharField(max_length=200, db_index=True)
    environment = models.ForeignKey(OdooEnvironment, on_delete=models.PROTECT,
                                    related_name="api_test_cases", db_index=True)
    endpoint = models.ForeignKey(APIEndpoint, on_delete=models.PROTECT, related_name="test_cases")
    test_user = models.ForeignKey(TestUser, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="api_test_cases",
                                  help_text="Blank = environment default connection probe identity.")
    headers = models.JSONField(default=dict, blank=True)
    query_params = models.JSONField(default=dict, blank=True)
    request_body = models.JSONField(default=dict, blank=True)
    expected_status = models.IntegerField(default=200)
    timeout_seconds = models.FloatField(default=10.0)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_status_code = models.IntegerField(null=True, blank=True)
    last_result = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def last_ok(self):
        return bool((self.last_result or {}).get("ok"))
