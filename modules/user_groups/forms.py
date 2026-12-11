"""User-group form (page layer); members are managed on the detail page."""
from django import forms

from .models import TestUserGroup


class TestUserGroupForm(forms.ModelForm):
    class Meta:
        model = TestUserGroup
        fields = ["environment", "name", "description", "modules", "is_active"]
        widgets = {
            "environment": forms.Select(attrs={"class": "form-select"}),
            "name": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. HRMS Employees – 100"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "modules": forms.TextInput(attrs={"class": "form-control", "placeholder": "HRMS (comma-separated)"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }
