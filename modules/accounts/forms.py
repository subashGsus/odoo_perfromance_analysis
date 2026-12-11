"""Platform-user creation/edit forms (password validators from settings apply)."""
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import Role

User = get_user_model()


class PlatformUserCreationForm(UserCreationForm):
    role = forms.ModelChoiceField(
        queryset=Role.objects.order_by("name"), required=True,
        help_text="Platform role — 'Report Viewer' is read-only.",
    )

    class Meta:
        model = User
        fields = ("username", "email", "first_name", "last_name", "phone", "role")
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control", "autocomplete": "username"}),
            "email": forms.EmailInput(attrs={"class": "form-control", "autocomplete": "email"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control", "autocomplete": "tel"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].widget.attrs["class"] = "form-select"
        self.fields["password1"].widget.attrs.update({"class": "form-control", "autocomplete": "new-password"})
        self.fields["password2"].widget.attrs.update({"class": "form-control", "autocomplete": "new-password"})


class PlatformUserEditForm(forms.ModelForm):
    """Edit an existing platform user (login username + profile + role).

    Password is optional: leave both fields blank to keep the current
    password, or fill both to set a new login password."""
    role = forms.ModelChoiceField(
        queryset=Role.objects.order_by("name"), required=True,
        help_text="Platform role — 'Report Viewer' is read-only.",
    )
    password1 = forms.CharField(
        label="New password", required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Leave blank to keep the current password.",
    )
    password2 = forms.CharField(
        label="Confirm new password", required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = User
        fields = ("username", "email", "first_name", "last_name", "phone", "role")
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control", "autocomplete": "username"}),
            "email": forms.EmailInput(attrs={"class": "form-control", "autocomplete": "email"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control", "autocomplete": "tel"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].widget.attrs["class"] = "form-select"
        self.fields["password1"].widget.attrs.update({"class": "form-control"})
        self.fields["password2"].widget.attrs.update({"class": "form-control"})

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1") or ""
        password2 = cleaned.get("password2") or ""
        if bool(password1) ^ bool(password2):
            empty = "password2" if password1 else "password1"
            self.add_error(empty, "Enter both password fields, or leave both blank "
                                  "to keep the current password.")
        elif password1:
            if password1 != password2:
                self.add_error("password2", "The two password fields didn't match.")
            else:
                candidate = type(self.instance)(
                    username=cleaned.get("username") or self.instance.username,
                    email=cleaned.get("email") or "",
                    first_name=cleaned.get("first_name") or "",
                    last_name=cleaned.get("last_name") or "",
                )
                try:
                    validate_password(password1, user=candidate)
                except ValidationError as exc:
                    self.add_error("password1", exc.messages)
        return cleaned
