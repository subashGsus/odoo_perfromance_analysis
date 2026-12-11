"""Audit recording service — the ONLY way modules write AuditLog rows."""
from modules.audit_logs.models import AuditLog


def _client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def record_audit(actor, action, entity_type="", entity_id="", message="", metadata=None, request=None):
    return AuditLog.objects.create(
        actor=actor if actor is not None and getattr(actor, "is_authenticated", False) else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        message=message,
        metadata=metadata or {},
        ip_address=_client_ip(request),
    )
