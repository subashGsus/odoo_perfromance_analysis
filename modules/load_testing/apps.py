from django.apps import AppConfig


class LoadTestingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "modules.load_testing"
    verbose_name = "Load Testing"
