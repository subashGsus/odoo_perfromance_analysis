"""Read-side queries for executions."""
from modules.core.utils import apply_ordering

from .models import TestExecution


def list_executions(status="", environment_id=None, search=""):
    qs = TestExecution.objects.select_related("configuration__environment", "configuration__scenario").all()
    if status:
        qs = qs.filter(status=status)
    if environment_id:
        qs = qs.filter(config_snapshot__environment_id=str(environment_id))
    if search:
        qs = qs.filter(configuration__name__icontains=search) | qs.filter(id__icontains=search)
    return apply_ordering(qs, ["created_at", "status"], "-created_at", "-created_at")
