"""Create-test form: builds a TestConfiguration + draft execution in one save."""
from django import forms

from modules.environments.models import OdooEnvironment
from modules.test_scenarios.models import TestScenario
from modules.user_groups.models import TestUserGroup

VU_PRESETS = [("20", "20 users"), ("50", "50 users"), ("100", "100 users"),
              ("200", "200 users (pilot target)"), ("300", "300 users"), ("500", "500 users"),
              ("custom", "Custom…")]


class CreateTestForm(forms.Form):
    name = forms.CharField(max_length=200, widget=forms.TextInput(attrs={"class": "form-control"}))
    environment = forms.ModelChoiceField(
        queryset=OdooEnvironment.objects.filter(is_active=True, is_deleted=False).order_by("name"),
        widget=forms.Select(attrs={"class": "form-select"}))
    scenario = forms.ModelChoiceField(
        required=False, queryset=TestScenario.objects.filter(is_active=True, is_deleted=False).order_by("name"),
        widget=forms.Select(attrs={"class": "form-select"}),
        help_text="Blank = login-only smoke (still allocates identities).")
    user_groups = forms.MultipleChoiceField(
        choices=[], widget=forms.CheckboxSelectMultiple,
        help_text="Combined distinct identities must be ≥ user count.")
    vu_preset = forms.ChoiceField(choices=VU_PRESETS, widget=forms.Select(attrs={"class": "form-select"}),
                                  label="Virtual users (preset)")
    user_count_custom = forms.IntegerField(required=False, min_value=1,
                                           widget=forms.NumberInput(attrs={"class": "form-control", "placeholder": "Custom VU count"}))
    spawn_rate = forms.IntegerField(initial=5, min_value=1, widget=forms.NumberInput(attrs={"class": "form-control"}))
    duration_seconds = forms.IntegerField(initial=300, min_value=5, widget=forms.NumberInput(attrs={"class": "form-control"}))
    think_time_min = forms.FloatField(initial=1.0, widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.5"}))
    think_time_max = forms.FloatField(initial=3.0, widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.5"}))
    timeout_seconds = forms.FloatField(initial=10.0, widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.5"}))
    locustfile = forms.ChoiceField(choices=[("hrms", "HRMS (employee token)"),
                                            ("manufacturing", "Manufacturing (web session)"),
                                            ("mixed", "Mixed")],
                                   widget=forms.Select(attrs={"class": "form-select"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        env_id = self.data.get("environment") if hasattr(self, "data") else None
        qs = TestUserGroup.objects.filter(is_deleted=False).order_by("name")
        if env_id:
            qs = qs.filter(environment_id=env_id)
        self.fields["user_groups"].choices = [(str(g.pk), f"{g.name} ({g.environment.name})") for g in qs]

    def cleaned_user_count(self):
        preset = self.cleaned_data.get("vu_preset")
        if preset and preset != "custom":
            return int(preset)
        return int(self.cleaned_data.get("user_count_custom") or 0)

    def clean(self):
        cleaned = super().clean()
        count = self.cleaned_user_count()
        if count < 1:
            self.add_error("user_count_custom", "Enter a custom user count or pick a preset.")
        else:
            cleaned["user_count"] = count
        if cleaned.get("think_time_max", 0) < cleaned.get("think_time_min", 0):
            self.add_error("think_time_max", "Must be >= think time min.")
        return cleaned
