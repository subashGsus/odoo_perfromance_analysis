"""Playwright browser-sample results (small controlled samples, never load).

High concurrency is Locust's job; browsers here answer one question:
does a REAL browser workflow load and run without JS errors?
"""
from django.db import models

from modules.core.models import TimeStampedUUIDModel
from modules.environments.models import OdooEnvironment
from modules.test_users.models import TestUser


class BrowserTestResult(TimeStampedUUIDModel):
    environment = models.ForeignKey(OdooEnvironment, on_delete=models.PROTECT,
                                    related_name="browser_results", db_index=True)
    test_user = models.ForeignKey(TestUser, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="browser_results")
    browser = models.CharField(max_length=30, default="chromium")
    headless = models.BooleanField(default=True)
    url = models.URLField(max_length=1000)
    final_url = models.URLField(max_length=1000, blank=True)
    page_title = models.CharField(max_length=500, blank=True)
    http_status = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=[
        ("passed", "Passed"), ("failed", "Failed"), ("error", "Error")], default="error", db_index=True)
    login_attempted = models.BooleanField(default=False)
    login_ok = models.BooleanField(default=False)
    navigation_ms = models.FloatField(null=True, blank=True)
    dom_content_loaded_ms = models.FloatField(null=True, blank=True)
    lcp_ms = models.FloatField(null=True, blank=True)
    duration_ms = models.FloatField(null=True, blank=True)
    failed_requests = models.JSONField(default=list, blank=True)
    js_exceptions = models.JSONField(default=list, blank=True)
    console_errors = models.JSONField(default=list, blank=True)
    screenshot_path = models.CharField(max_length=500, blank=True)
    error_message = models.TextField(blank=True)
    created_by = models.ForeignKey("accounts.ApplicationUser", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="browser_results")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["environment", "status"])]

    def __str__(self):
        return f"BrowserTest {self.browser} {self.status} {self.url[:60]}"
