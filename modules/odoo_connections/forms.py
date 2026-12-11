"""Connection create/edit form (page layer). Credential blank on edit = keep existing."""
from django import forms

from .models import OdooConnection


class ConnectionForm(forms.ModelForm):
    credential = forms.CharField(
        required=False, label="Probe password / API key",
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
        help_text="Stored Fernet-encrypted. Leave blank when editing to keep the current value.",
    )

    class Meta:
        model = OdooConnection
        fields = ["name", "auth_type", "base_url", "probe_username", "timeout_seconds",
                  "verify_tls", "is_default", "is_active", "notes"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "auth_type": forms.Select(attrs={"class": "form-select"}),
            "base_url": forms.URLInput(attrs={"class": "form-control", "placeholder": "Blank = environment URL"}),
            "probe_username": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. ANM001 or odoo username"}),
            "timeout_seconds": forms.NumberInput(attrs={"class": "form-control", "step": "0.5", "min": "1"}),
            "verify_tls": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "is_default": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def clean_base_url(self):
        return self.cleaned_data.get("base_url", "").rstrip("/")

    def clean(self):
        cleaned = super().clean()
        if self.instance.pk is None and not cleaned.get("credential") and not self.initial.get("credential"):
            # creation without an existing instance: credential required (probe identity needs it)
            if not self.data.get("credential"):
                self.add_error("credential", "Required when creating a connection (probe identity password/API key).")
        return cleaned
