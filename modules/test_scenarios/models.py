"""Test scenarios: ordered steps (endpoint + payload template + wait + expectations).

A scenario is a reusable definition; execution-time binding (environment,
user groups, counts) happens in Stage 5 test configurations. Steps reference
registry endpoints OR an explicit custom path (e.g. Manufacturing web calls).
"""
from django.db import models

from modules.api_registry.models import APIEndpoint
from modules.core.models import SoftDeleteModel
from modules.environments.models import OdooEnvironment

MODULE_CHOICES = [("HRMS", "HRMS"), ("Manufacturing", "Manufacturing"),
                  ("Mixed", "Mixed"), ("Custom", "Custom")]

EXECUTION_TYPES = [
    ("sequential", "Sequential"),
    ("concurrent", "Concurrent"),
    ("mixed", "Mixed"),
    ("randomized", "Randomized"),
    ("role_based", "Role-based"),
]


class TestScenario(SoftDeleteModel):
    name = models.CharField(max_length=200, db_index=True)
    environment = models.ForeignKey(OdooEnvironment, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="scenarios",
                                    help_text="Blank = environment chosen at execution time.")
    module = models.CharField(max_length=50, choices=MODULE_CHOICES, default="HRMS", db_index=True)
    execution_type = models.CharField(max_length=50, choices=EXECUTION_TYPES, default="sequential")
    description = models.TextField(blank=True)
    is_preset = models.BooleanField(default=False, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ScenarioStep(SoftDeleteModel):
    scenario = models.ForeignKey(TestScenario, on_delete=models.CASCADE, related_name="steps")
    order = models.PositiveIntegerField(db_index=True)
    step_name = models.CharField(max_length=200, blank=True)
    endpoint = models.ForeignKey(APIEndpoint, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="scenario_steps")
    custom_path = models.CharField(max_length=500, blank=True)
    method = models.CharField(max_length=10, default="GET")
    payload_template = models.JSONField(default=dict, blank=True)
    query_params = models.JSONField(default=dict, blank=True)
    expected_status = models.IntegerField(default=200)
    wait_seconds_after = models.FloatField(default=0.0)
    weight = models.PositiveIntegerField(default=1, help_text="Randomized/mixed execution weight.")
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["order"]
        constraints = [models.UniqueConstraint(fields=["scenario", "order"],
                                               condition=models.Q(is_deleted=False),
                                               name="unique_step_order_per_scenario")]

    def __str__(self):
        target = self.endpoint.path if self.endpoint_id else self.custom_path
        return f"{self.scenario.name} #{self.order} {self.method} {target}"
