"""Connection + auth-configuration business logic (views stay thin)."""
from django.db import transaction

from modules.audit_logs.services.audit import record_audit
from modules.odoo_connections.models import AuthenticationConfiguration, OdooConnection

from .credentials import encrypt_credential


def ensure_auth_config(environment, auth_type):
    config, _created = AuthenticationConfiguration.objects.get_or_create(
        environment=environment, auth_type=auth_type, is_deleted=False,
        defaults={"display_name": f"{environment.name} · {auth_type}"},
    )
    return config


@transaction.atomic
def create_connection(actor, environment, *, name, auth_type, base_url="", probe_username="",
                      credential="", timeout_seconds=10.0, verify_tls=True, is_default=False,
                      is_active=True, notes="", auth_config=None, request=None):
    if is_default:
        OdooConnection.all_objects.filter(environment=environment, is_deleted=False).update(is_default=False)
    ciphertext, fingerprint = encrypt_credential(credential)
    connection = OdooConnection.objects.create(
        environment=environment, name=name, auth_type=auth_type,
        base_url=base_url, probe_username=probe_username,
        credential_encrypted=ciphertext, credential_fingerprint=fingerprint,
        timeout_seconds=timeout_seconds, verify_tls=verify_tls, is_default=is_default,
        is_active=is_active,
        notes=notes, auth_config=auth_config or ensure_auth_config(environment, auth_type),
    )
    record_audit(actor, "connection.created", "odoo_connections.OdooConnection", connection.pk,
                 f"Created connection '{name}' ({auth_type}) for {environment.name}",
                 request=request)
    return connection


@transaction.atomic
def update_connection(actor, connection, *, data, credential=None, request=None):
    """`credential=None` keeps the stored secret; a non-empty string rotates it."""
    update_fields = []
    for field in ("name", "base_url", "auth_type", "probe_username",
                  "timeout_seconds", "verify_tls", "is_default", "is_active", "notes", "auth_config"):
        if field in data:
            setattr(connection, field, data[field])
            update_fields.append(field)
    if data.get("is_default"):
        OdooConnection.all_objects.filter(
            environment=connection.environment, is_deleted=False).exclude(pk=connection.pk).update(is_default=False)
        if "is_default" not in update_fields:
            update_fields.append("is_default")
    if credential:
        ciphertext, fingerprint = encrypt_credential(credential)
        connection.credential_encrypted = ciphertext
        connection.credential_fingerprint = fingerprint
        update_fields += ["credential_encrypted", "credential_fingerprint"]
    if update_fields:
        connection.save(update_fields=sorted(set(update_fields)))
    record_audit(actor, "connection.updated", "odoo_connections.OdooConnection", connection.pk,
                 f"Updated connection '{connection.name}'", request=request)
    return connection
