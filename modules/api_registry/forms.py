"""Endpoint form + discovery forms (page layer)."""
import json

from django import forms

from modules.api_registry.models import APIEndpoint, CATEGORIES
from modules.environments.models import OdooEnvironment


class EndpointForm(forms.ModelForm):
    class Meta:
        model = APIEndpoint
        fields = ["environment", "name", "module", "path", "method", "auth_method",
                  "expected_status", "timeout_seconds", "description", "is_active"]
        widgets = {
            "environment": forms.Select(attrs={"class": "form-select"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "module": forms.Select(attrs={"class": "form-select"}, choices=[(c, c) for c in CATEGORIES]),
            "path": forms.TextInput(attrs={"class": "form-control", "placeholder": "/api/v1/hrms/leaves/balance"}),
            "method": forms.Select(attrs={"class": "form-select"}),
            "auth_method": forms.TextInput(attrs={"class": "form-control"}),
            "expected_status": forms.NumberInput(attrs={"class": "form-control"}),
            "timeout_seconds": forms.NumberInput(attrs={"class": "form-control", "step": "0.5"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class DiscoveryScanForm(forms.Form):
    path = forms.CharField(
        label="Odoo addon directory (server path)",
        widget=forms.TextInput(attrs={"class": "form-control",
                                      "placeholder": r"D:\kankriya_test\kankriya_hrms"}),
        help_text="Static @http.route scan. Discovered endpoints are created INACTIVE for review.")
    environment = forms.ModelChoiceField(
        required=False, queryset=OdooEnvironment.objects.filter(is_deleted=False).order_by("name"),
        widget=forms.Select(attrs={"class": "form-select"}),
        help_text="Blank = global registry entries.")


class OpenAPIDiscoveryForm(forms.Form):
    file = forms.FileField(label="OpenAPI JSON file",
                           widget=forms.FileInput(attrs={"class": "form-control", "accept": ".json"}))
    environment = forms.ModelChoiceField(
        required=False, queryset=OdooEnvironment.objects.filter(is_deleted=False).order_by("name"),
        widget=forms.Select(attrs={"class": "form-select"}))


def json_field_error(value):
    """Validate a JSON textarea value; return parsed or raise forms.ValidationError."""
    value = (value or "").strip()
    if not value:
        return {}
    try:
        return json.loads(value)
    except ValueError as exc:
        raise forms.ValidationError(f"Invalid JSON: {exc}") from exc
