"""Stage 3 tests: test-user import (canonical HR format), seed command, pages, export safety."""
import csv
import io
import os
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from modules.environments.models import OdooEnvironment
from modules.odoo_connections.services.credentials import decrypt_credential
from modules.test_users.models import TestUser
from modules.test_users.services.importer import import_test_users

CANONICAL = (
    "Employee Name,Email,Phone Number,Employee ID,App Password,Odoo ID,Status\n"
    "User One,one@example.com,111,ANM001,pass-one-12,29,created\n"
    "User Two,two@example.com,222,ANM002,pass-two-12,30,created\n"
    "User Two Dup,two@example.com,222,ANM002,pass-dup-123,30,created\n"
    "User Three,three@example.com,333,ANM003,,31,created\n"
    "No Code,nc@example.com,444,,pass-nocode1,32,created\n"
)


class ImportTests(TestCase):
    def setUp(self):
        self.env = OdooEnvironment.objects.create(name="Local Odoo", base_url="http://odoo.test")

    def test_canonical_import_with_row_errors_and_distinct_passwords(self):
        result = import_test_users(None, self.env, CANONICAL.encode(), "employees.csv")
        self.assertEqual(result["created"], 2)
        self.assertEqual(len(result["errors"]), 3)  # duplicate, empty password, empty code
        u1 = TestUser.objects.get(employee_code="ANM001")
        u2 = TestUser.objects.get(employee_code="ANM002")
        self.assertEqual(decrypt_credential(u1.credential_encrypted), "pass-one-12")
        self.assertEqual(decrypt_credential(u2.credential_encrypted), "pass-two-12")
        self.assertEqual(u1.odoo_record_id, "29")
        self.assertEqual(u1.external_status, "created")

    def test_reimport_updates_password_and_dry_run_writes_nothing(self):
        import_test_users(None, self.env, CANONICAL.encode(), "employees.csv")
        updated_csv = ("Employee Name,Email,Phone Number,Employee ID,App Password,Odoo ID,Status\n"
                       "User One,one@example.com,111,ANM001,new-pass-999,29,created\n"
                       "User Nine,nine@example.com,999,ANM009,pass-nine-1,39,created\n")
        dry = import_test_users(None, self.env, updated_csv.encode(), "x.csv", dry_run=True)
        self.assertEqual((dry["created"], dry["updated"]), (1, 1))
        self.assertFalse(TestUser.objects.filter(employee_code="ANM009").exists())
        real = import_test_users(None, self.env, updated_csv.encode(), "x.csv")
        self.assertEqual((real["created"], real["updated"]), (1, 1))
        u1 = TestUser.objects.get(employee_code="ANM001")
        self.assertEqual(decrypt_credential(u1.credential_encrypted), "new-pass-999")

    def test_excel_import_native_headers(self):
        import openpyxl

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["employee_code", "password", "department", "role"])
        ws.append(["ANM100", "excel-pass-1", "Production", "Employee"])
        buffer = io.BytesIO()
        wb.save(buffer)
        result = import_test_users(None, self.env, buffer.getvalue(), "users.xlsx")
        self.assertEqual(result["created"], 1)
        user = TestUser.objects.get(employee_code="ANM100")
        self.assertEqual(user.department, "Production")

    def test_export_has_no_passwords(self):
        import_test_users(None, self.env, CANONICAL.encode(), "employees.csv")
        from modules.accounts.models import Role
        from django.contrib.auth import get_user_model
        from django.core.management import call_command

        call_command("seed_roles", verbosity=0)
        viewer = get_user_model().objects.create_user(
            "viewer1", password="Viewer#2026x", role=Role.objects.get(slug="report_viewer"))
        self.client.force_login(viewer)
        resp = self.client.get(reverse("test-user-export"))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn("ANM001", body)
        self.assertNotIn("pass-one-12", body)
        self.assertNotIn("pass-two-12", body)

    def test_seed_command_fallback_generation_and_export(self):
        with mock.patch.dict(os.environ, {"TEST_USER_PASSWORD": "Fallback#2026"}):
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                export_path = os.path.join(tmp, "emp.csv")
                call_command("seed_test_users", count=3, environment_name="Seed Env",
                             generate=True, export_csv=export_path, verbosity=0)
                codes = list(TestUser.objects.filter(
                    environment__name="Seed Env").order_by("employee_code").values_list("employee_code", flat=True))
                self.assertEqual(codes, ["EMP-9001", "EMP-9002", "EMP-9003"])
                with open(export_path, newline="", encoding="utf-8") as fh:
                    rows = list(csv.reader(fh))
                self.assertEqual(rows[0], ["employee_code", "app_password", "department"])
                self.assertEqual(len(rows), 4)
                user = TestUser.objects.get(employee_code="EMP-9001")
                self.assertEqual(user.department, "Production")
                self.assertEqual(decrypt_credential(user.credential_encrypted), "Fallback#2026")

    def test_seed_command_file_mode(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hr.csv"
            path.write_text(CANONICAL, encoding="utf-8")
            call_command("seed_test_users", file=str(path), environment_name="File Env", verbosity=0)
        self.assertTrue(TestUser.objects.filter(employee_code="ANM001", environment__name="File Env").exists())
