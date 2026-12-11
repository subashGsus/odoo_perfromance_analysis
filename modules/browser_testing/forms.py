"""Browser sample run form (page layer)."""
from django import forms

from modules.environments.models import OdooEnvironment
from modules.test_users.models import TestUser


class BrowserRunForm(forms.Form):
    environment = forms.ModelChoiceField(
        queryset=OdooEnvironment.objects.filter(is_active=True, is_deleted=False).order_by("name"),
        widget=forms.Select(attrs={"class": "form-select"}))
    test_user = forms.ModelChoiceField(
        required=False,
        queryset=TestUser.objects.filter(auth_type="web_session", is_active=True, is_deleted=False).order_by("employee_code"),
        widget=forms.Select(attrs={"class": "form-select"}),
        help_text="Web-login identity (blank = page-load sample without login).")
    browser = forms.ChoiceField(choices=[("chromium", "Chromium"), ("firefox", "Firefox"), ("webkit", "WebKit")],
                                widget=forms.Select(attrs={"class": "form-select"}))
    attempt_login = forms.BooleanField(required=False, widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
                                       label="Attempt web login with the selected identity / web connection probe")
    navigate_paths = forms.CharField(required=False, initial="/web",
                                     widget=forms.TextInput(attrs={"class": "form-control"}),
                                     help_text="Comma-separated paths to visit after login page (e.g. /web, /web#action=...).")
    headless = forms.BooleanField(required=False, initial=True,
                                  widget=forms.CheckboxInput(attrs={"class": "form-check-input"}))
