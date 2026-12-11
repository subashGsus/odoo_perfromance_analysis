"""CSV/Excel import for test users (canonical HR format + tolerant native aliases).

Canonical HR file header:
  Employee Name, Email, Phone Number, Employee ID, App Password, Odoo ID, Status
Native platform headers also accepted: employee_code, name, email, phone,
password/app_password, odoo_record_id, department, role, category, company,
branch, auth_type, username.

Row errors are reported, never silent: duplicates in file, empty code,
empty password for a new user, unknown role/auth values.
"""
import csv
import io
import uuid

from django.core.exceptions import ValidationError
from django.db import transaction

from modules.audit_logs.services.audit import record_audit
from modules.odoo_connections.models import AuthenticationType
from modules.odoo_connections.services.credentials import encrypt_credential
from modules.test_users.models import TestUser, TestUserRole

HEADER_MAP = {
    "employee name": "name", "name": "name", "full name": "name",
    "email": "email", "work email": "email",
    "phone number": "phone", "phone": "phone", "mobile": "phone",
    "employee id": "code", "employee_code": "code", "code": "code",
    "app password": "password", "password": "password", "app_password": "password",
    "odoo id": "odoo_record_id", "odoo_record_id": "odoo_record_id", "odoo id (res.users/hr.employee)": "odoo_record_id",
    "status": "external_status",
    "department": "department", "role": "role", "category": "category",
    "company": "company", "branch": "branch",
    "auth_type": "auth_type", "auth type": "auth_type",
    "username": "username", "odoo username": "username",
}
ROLE_BY_LOWER = {choice.value.lower(): choice.value for choice in TestUserRole}
AUTH_BY_LOWER = {choice.value.lower(): choice.value for choice in AuthenticationType}
AUTH_ALIASES = {"employee_token": "employee_token", "token": "employee_token",
                "web_session": "web_session", "session": "web_session",
                "json2": "json2", "custom": "custom_api", "custom_api": "custom_api"}


class ImportFormatError(ValidationError):
    pass


def _normalize_header(header):
    mapped = []
    for raw in header:
        key = HEADER_MAP.get(str(raw).strip().lower())
        mapped.append(key)
    return mapped


def parse_rows(data: bytes, filename: str):
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        import openpyxl

        workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheet = workbook.active
        rows = [[("" if cell is None else str(cell)) for cell in row]
                for row in sheet.iter_rows(values_only=True)]
        workbook.close()
    else:
        text = data.decode("utf-8-sig")
        rows = [row for row in csv.reader(io.StringIO(text)) if any(c.strip() for c in row)]
    if not rows:
        raise ImportFormatError("File is empty.")
    header = _normalize_header(rows[0])
    if "code" not in header:
        raise ImportFormatError(
            f"Missing required column: Employee ID / employee_code. Header found: {rows[0]}")
    records = []
    for raw in rows[1:]:
        rec = {}
        for key, value in zip(header, raw):
            if key:
                rec[key] = (value or "").strip()
        records.append(rec)
    return records


def _resolve_role(value, default_role):
    if not value:
        return default_role, None
    resolved = ROLE_BY_LOWER.get(value.strip().lower())
    return (resolved, None) if resolved else (None, f"Unknown role '{value}'.")


def _resolve_auth(value, default_auth_type):
    if not value:
        return default_auth_type, None
    key = value.strip().lower().replace(" ", "_").replace("-", "_")
    resolved = AUTH_ALIASES.get(key) or AUTH_BY_LOWER.get(key)
    return (resolved, None) if resolved else (None, f"Unknown auth_type '{value}'.")


@transaction.atomic
def import_test_users(actor, environment, data: bytes, filename: str, *, dry_run=False,
                      default_role=TestUserRole.EMPLOYEE,
                      default_auth_type=AuthenticationType.EMPLOYEE_TOKEN,
                      source_label="", request=None):
    records = parse_rows(data, filename)
    batch_id = uuid.uuid4().hex
    created = updated = 0
    errors = []
    seen_codes = set()

    for index, rec in enumerate(records, start=2):  # spreadsheet row number (header = 1)
        code = rec.get("code", "")
        row_error = None
        role = auth_type = None
        if not code:
            row_error = "Empty Employee ID."
        elif code in seen_codes:
            row_error = "Duplicate Employee ID in file."
        else:
            seen_codes.add(code)
            role, role_error = _resolve_role(rec.get("role", ""), default_role)
            auth_type, auth_error = _resolve_auth(rec.get("auth_type", ""), default_auth_type)
            if role_error:
                row_error = role_error
            elif auth_error:
                row_error = auth_error

        existing = None
        if code and not row_error:
            existing = TestUser.objects.filter(
                environment=environment, employee_code=code, is_deleted=False).first()
            if not rec.get("password") and existing is None:
                row_error = "Empty App Password for a new test user."

        if row_error:
            errors.append({"row": index, "code": code, "message": row_error})
            continue

        if dry_run:
            if existing:
                updated += 1
            else:
                created += 1
            continue

        fields = {
            "name": rec.get("name", ""), "email": rec.get("email", ""),
            "phone": rec.get("phone", ""), "odoo_record_id": rec.get("odoo_record_id", ""),
            "username": rec.get("username", ""), "department": rec.get("department", ""),
            "company": rec.get("company", ""), "branch": rec.get("branch", ""),
            "category": rec.get("category", ""), "external_status": rec.get("external_status", ""),
            "role": role, "auth_type": auth_type, "import_batch": batch_id,
            "source_file": source_label or filename,
        }
        if rec.get("password"):
            ciphertext, fingerprint = encrypt_credential(rec["password"])
            fields["credential_encrypted"] = ciphertext
            fields["credential_fingerprint"] = fingerprint
        if existing:
            for key, value in fields.items():
                setattr(existing, key, value)
            existing.save()
            updated += 1
        else:
            TestUser.objects.create(environment=environment, employee_code=code, **fields)
            created += 1

    result = {
        "batch_id": batch_id, "dry_run": dry_run, "total_rows": len(records),
        "created": created, "updated": updated, "errors": errors,
        "environment": environment.name,
    }
    if not dry_run:
        record_audit(actor, "test_users.imported", "test_users.TestUser", batch_id,
                     f"Imported test users into {environment.name}: created={created} "
                     f"updated={updated} errors={len(errors)}",
                     metadata={"created": created, "updated": updated,
                               "error_count": len(errors), "file": filename},
                     request=request)
    return result
