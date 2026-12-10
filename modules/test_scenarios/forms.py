"""Scenario (meta) form; steps are edited on the builder page (classic POST)."""
from django import forms

from .models import TestScenario


class ScenarioForm(forms.ModelForm):
    class Meta:
        model = TestScenario
        fields = ["name", "environment", "module", "execution_type", "description", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "environment": forms.Select(attrs={"class": "form-select"}),
            "module": forms.Select(attrs={"class": "form-select"}),
            "execution_type": forms.Select(attrs={"class": "form-select"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }
