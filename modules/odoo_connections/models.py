"""Odoo connections + authentication configurations.

A connection = "how to reach and authenticate to one environment for tests".
Credentials (probe password / API key) are stored ONLY Fernet-encrypted
(credential_encrypted) with a non-reversible fingerprint for masked display.
"""
from django.db import models

from modules.core.models import SoftDeleteModel
from modules.environments.models import OdooEnvironment


class AuthenticationType(models.TextChoices):
    EMPLOYEE_TOKEN = "employee_token", "Custom Employee API (Bearer token)"
    WEB_SESSION = "web_session", "Odoo Web Login (session cookies)"
    JSON2 = "json2", "Odoo JSON-2 API"
    CUSTOM_API = "custom_api", "Custom API (explicitly configured)"


class TestStatus(models.TextChoices):
    NOT_TESTED = "not_tested", "Not tested"
    PASSED = "passed", "Passed"
    FAILED = "failed", "Failed"


class AuthenticationConfiguration(SoftDeleteModel):
    """Adapter configuration per environment+auth type (endpoints, payload shape)."""
    environment = models.ForeignKey(OdooEnvironment, on_delete=models.CASCADE,
                                    related_name="auth_configurations")
    auth_type = models.CharField(max_length=50, choices=AuthenticationType.choices, db_index=True)
    display_name = models.CharField(max_length=150, blank=True)
    login_endpoint = models.CharField(max_length=500, blank=True,
                                      help_text="Blank = adapter default for this auth type.")
    me_endpoint = models.CharField(max_length=500, blank=True)
    token_header = models.CharField(max_length=100, default="Authorization")
    config = models.JSONField(default=dict, blank=True,
                              help_text="Adapter-specific settings (paths, payload template, ...).")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["environment__name", "auth_type"]
        constraints = [models.UniqueConstraint(fields=["environment", "auth_type"],
                                               condition=models.Q(is_deleted=False),
                                               name="unique_auth_config_per_env_type")]

    def __str__(self):
        return f"{self.environment.name} · {self.get_auth_type_display()}"


class OdooConnection(SoftDeleteModel):
    environment = models.ForeignKey(OdooEnvironment, on_delete=models.CASCADE, related_name="connections")
    name = models.CharField(max_length=150)
    base_url = models.URLField(max_length=500, blank=True,
                               help_text="Blank = use the environment base URL.")
    auth_type = models.CharField(max_length=50, choices=AuthenticationType.choices, db_index=True)
    auth_config = models.ForeignKey(AuthenticationConfiguration, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="connections")
    probe_username = models.CharField(max_length=150, blank=True,
                                      help_text="Probe identity for connection tests (employee_code or Odoo login).")
    credential_encrypted = models.TextField(blank=True)
    credential_fingerprint = models.CharField(max_length=32, blank=True)
    timeout_seconds = models.FloatField(default=10.0)
    verify_tls = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)
    last_test_status = models.CharField(max_length=20, choices=TestStatus.choices,
                                        default=TestStatus.NOT_TESTED)
    last_tested_at = models.DateTimeField(null=True, blank=True)
    last_test_results = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["environment__name", "name"]
        constraints = [models.UniqueConstraint(fields=["environment", "name"],
                                               condition=models.Q(is_deleted=False),
                                               name="unique_connection_per_env_name")]

    def __str__(self):
        return f"{self.environment.name} :: {self.name}"

    @property
    def effective_base_url(self):
        return (self.base_url or self.environment.base_url).rstrip("/")

    @property
    def credential_set(self):
        return bool(self.credential_encrypted)
