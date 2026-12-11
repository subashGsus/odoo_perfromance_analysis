"""Odoo environments (local, staging, odoo.sh, ...). One row per target Odoo."""
from django.db import models

from modules.core.models import SoftDeleteModel


class EnvironmentType(models.TextChoices):
    DEVELOPMENT = "Development", "Development"
    STAGING = "Staging", "Staging"
    UAT = "UAT", "UAT"
    PRODUCTION = "Production", "Production"


class ConnectionStatus(models.TextChoices):
    NOT_TESTED = "not_tested", "Not tested"
    OK = "ok", "OK"
    FAILED = "failed", "Failed"


class OdooEdition(models.TextChoices):
    COMMUNITY = "Community", "Community"
    ENTERPRISE = "Enterprise", "Enterprise"
    CUSTOM = "Custom", "Custom"
    UNKNOWN = "", "Unknown"


class OdooEnvironment(SoftDeleteModel):
    name = models.CharField(max_length=150, unique=True)
    project = models.CharField(max_length=150, blank=True)
    base_url = models.URLField(max_length=500)
    odoo_version = models.CharField(max_length=50, blank=True)
    edition = models.CharField(max_length=50, choices=OdooEdition.choices, blank=True)
    db_name = models.CharField(max_length=150, blank=True)
    env_type = models.CharField(max_length=50, choices=EnvironmentType.choices,
                                default=EnvironmentType.DEVELOPMENT, db_index=True)
    default_auth_type = models.CharField(max_length=50, default="employee_token")
    is_active = models.BooleanField(default=True, db_index=True)
    connection_status = models.CharField(max_length=20, choices=ConnectionStatus.choices,
                                         default=ConnectionStatus.NOT_TESTED)
    last_tested_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.base_url})"

    @property
    def is_production(self):
        return self.env_type == EnvironmentType.PRODUCTION
