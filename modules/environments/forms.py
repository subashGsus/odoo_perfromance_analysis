"""Environment create/edit form (page layer)."""
from django import forms

from .models import OdooEnvironment


class EnvironmentForm(forms.ModelForm):
    class Meta:
        model = OdooEnvironment
        fields = ["name", "project", "base_url", "odoo_version", "edition", "db_name",
                  "env_type", "default_auth_type", "is_active", "notes"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "project": forms.TextInput(attrs={"class": "form-control"}),
            "base_url": forms.URLInput(attrs={"class": "form-control", "placeholder": "http://localhost:8023 or https://x.odoo.sh"}),
            "odoo_version": forms.TextInput(attrs={"class": "form-control", "placeholder": "19"}),
            "edition": forms.Select(attrs={"class": "form-select"}),
            "db_name": forms.TextInput(attrs={"class": "form-control"}),
            "env_type": forms.Select(attrs={"class": "form-select"}),
            "default_auth_type": forms.Select(attrs={"class": "form-select"}, choices=[
                ("employee_token", "Custom Employee API (Bearer)"),
                ("web_session", "Odoo Web Login (session)"),
                ("json2", "Odoo JSON-2 API"),
                ("custom_api", "Custom API"),
            ]),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def clean_base_url(self):
        return self.cleaned_data["base_url"].rstrip("/")
