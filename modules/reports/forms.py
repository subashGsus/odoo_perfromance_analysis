"""Report generation forms (single execution + comparison)."""
from django import forms

from modules.reports.models import FORMATS, REPORT_TYPES
from modules.test_execution.models import TestExecution


def _execution_queryset():
    return TestExecution.objects.order_by("-created_at")[:100]


class ReportGenerateForm(forms.Form):
    execution = forms.ModelChoiceField(
        queryset=_execution_queryset(), widget=forms.Select(attrs={"class": "form-select"}),
        help_text="Execution to report on.")
    report_type = forms.ChoiceField(
        choices=[c for c in REPORT_TYPES if c[0] != "comparison"],
        widget=forms.Select(attrs={"class": "form-select"}))
    format = forms.ChoiceField(choices=FORMATS, widget=forms.Select(attrs={"class": "form-select"}))
    title = forms.CharField(required=False, max_length=250,
                            widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Optional custom title"}))


class ComparisonReportForm(forms.Form):
    executions = forms.MultipleChoiceField(
        choices=[], widget=forms.CheckboxSelectMultiple,
        help_text="Tick at least 2 executions. Order here is baseline → latest by creation time "
                  "(deltas are computed against the first ticked).")
    format = forms.ChoiceField(choices=FORMATS, widget=forms.Select(attrs={"class": "form-select"}))
    title = forms.CharField(required=False, max_length=250,
                            widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Optional custom title"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["executions"].choices = [
            (str(e.pk), f"{e.created_at:%Y-%m-%d %H:%M} · {(e.config_snapshot or {}).get('configuration_name', '')} "
                        f"· {(e.config_snapshot or {}).get('scenario_name', '')} · {e.planned_users} VU · {e.status}")
            for e in _execution_queryset()
        ]

    def clean_executions(self):
        values = self.cleaned_data["executions"]
        if len(values) < 2:
            raise forms.ValidationError("Select at least 2 executions to compare.")
        return values
