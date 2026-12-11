"""API test case form (page layer). JSON fields hand-edited as text in templates via service pages."""
from django import forms

from modules.api_registry.models import APIEndpoint

from .models import APITestCase


class APITestCaseForm(forms.ModelForm):
    class Meta:
        model = APITestCase
        fields = ["name", "environment", "endpoint", "test_user", "expected_status",
                  "timeout_seconds", "description", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "environment": forms.Select(attrs={"class": "form-select"}),
            "endpoint": forms.Select(attrs={"class": "form-select"}),
            "test_user": forms.Select(attrs={"class": "form-select"}),
            "expected_status": forms.NumberInput(attrs={"class": "form-control"}),
            "timeout_seconds": forms.NumberInput(attrs={"class": "form-control", "step": "0.5"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["endpoint"].queryset = APIEndpoint.objects.filter(is_deleted=False).order_by("path")
        self.fields["test_user"].required = False
        self.fields["test_user"].help_text = "Blank = environment default connection probe identity."
