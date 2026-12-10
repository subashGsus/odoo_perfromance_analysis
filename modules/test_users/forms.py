"""TestUser manual form + import upload form (page layer)."""
from django import forms

from modules.environments.models import OdooEnvironment
from modules.test_users.models import TestUser


class TestUserForm(forms.ModelForm):
    password = forms.CharField(
        required=False, label="App Password / Credential",
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
        help_text="Required on create. Leave blank on edit to keep the current password.",
    )

    class Meta:
        model = TestUser
        fields = ["environment", "employee_code", "name", "email", "phone", "odoo_record_id",
                  "username", "role", "department", "company", "branch", "category",
                  "auth_type", "is_active"]
        widgets = {
            "environment": forms.Select(attrs={"class": "form-select"}),
            "employee_code": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. ANM001"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "odoo_record_id": forms.TextInput(attrs={"class": "form-control"}),
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "role": forms.Select(attrs={"class": "form-select"}),
            "department": forms.TextInput(attrs={"class": "form-control"}),
            "company": forms.TextInput(attrs={"class": "form-control"}),
            "branch": forms.TextInput(attrs={"class": "form-control"}),
            "category": forms.TextInput(attrs={"class": "form-control"}),
            "auth_type": forms.Select(attrs={"class": "form-select"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean(self):
        cleaned = super().clean()
        if self.instance.pk is None and not cleaned.get("password"):
            self.add_error("password", "Password is required when creating a test user.")
        return cleaned


class TestUserImportForm(forms.Form):
    environment = forms.ModelChoiceField(
        queryset=OdooEnvironment.objects.filter(is_active=True, is_deleted=False).order_by("name"),
        widget=forms.Select(attrs={"class": "form-select"}))
    import_file = forms.FileField(
        label="CSV / Excel file (.csv, .xlsx)",
        help_text="Canonical columns: Employee Name, Email, Phone Number, Employee ID, "
                  "App Password, Odoo ID, Status. Max 5 MB.",
        widget=forms.FileInput(attrs={"class": "form-control", "accept": ".csv,.xlsx"}))
    dry_run = forms.BooleanField(required=False, initial=True,
                                 widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
                                 label="Dry run only (validate, do not save)")

    def clean_import_file(self):
        uploaded = self.cleaned_data["import_file"]
        if uploaded.size > 5 * 1024 * 1024:
            raise forms.ValidationError("File is larger than 5 MB.")
        if not uploaded.name.lower().endswith((".csv", ".xlsx")):
            raise forms.ValidationError("Only .csv or .xlsx files are accepted.")
        return uploaded
