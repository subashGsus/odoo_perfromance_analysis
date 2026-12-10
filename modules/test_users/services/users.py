"""Single test-user create/update service (API, pages, seed command share this)."""
from django.core.exceptions import ValidationError
from django.db import transaction

from modules.audit_logs.services.audit import record_audit
from modules.odoo_connections.services.credentials import encrypt_credential
from modules.test_users.models import TestUser


@transaction.atomic
def create_test_user(actor, environment, *, employee_code, password, name="", email="", phone="",
                     odoo_record_id="", username="", role="Employee", department="", company="",
                     branch="", category="", auth_type="employee_token", is_active=True,
                     request=None, source_file="manual"):
    if TestUser.objects.filter(environment=environment, employee_code=employee_code,
                               is_deleted=False).exists():
        raise ValidationError({"employee_code": ["A test user with this code already exists in this environment."]})
    if not password:
        raise ValidationError({"password": ["Password is required."]})
    ciphertext, fingerprint = encrypt_credential(password)
    user = TestUser.objects.create(
        environment=environment, employee_code=employee_code, name=name, email=email,
        phone=phone, odoo_record_id=odoo_record_id, username=username, role=role,
        department=department, company=company, branch=branch, category=category,
        auth_type=auth_type, credential_encrypted=ciphertext,
        credential_fingerprint=fingerprint, is_active=is_active, source_file=source_file)
    record_audit(actor, "test_user.created", "test_users.TestUser", user.pk,
                 f"Created test user {employee_code} in {environment.name} (role={role})",
                 request=request)
    return user


@transaction.atomic
def update_test_user(actor, user, *, data, password=None, request=None):
    for field in ("name", "email", "phone", "odoo_record_id", "username", "role", "department",
                  "company", "branch", "category", "auth_type", "is_active"):
        if field in data:
            setattr(user, field, data[field])
    if password:
        ciphertext, fingerprint = encrypt_credential(password)
        user.credential_encrypted = ciphertext
        user.credential_fingerprint = fingerprint
    user.save()
    record_audit(actor, "test_user.updated", "test_users.TestUser", user.pk,
                 f"Updated test user {user.employee_code}", request=request)
    return user
