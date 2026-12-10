"""Stage 2 tests: auth pages, role seeding, permission checks, user toggle API."""
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from modules.accounts.models import Role
from modules.audit_logs.models import AuditLog

User = get_user_model()

STRONG = "Engineer#2026x"


class RoleSeedTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)

    def test_seed_roles_idempotent(self):
        call_command("seed_roles", verbosity=0)
        self.assertEqual(Role.objects.count(), 5)
        slugs = set(Role.objects.values_list("slug", flat=True))
        self.assertEqual(slugs, {"super_admin", "admin", "pt_manager", "testing_engineer", "report_viewer"})

    def test_super_admin_has_all_engineer_cannot_manage_users(self):
        super_role = Role.objects.get(slug="super_admin")
        engineer_role = Role.objects.get(slug="testing_engineer")
        admin_user = User.objects.create_user("boss", password=STRONG, role=super_role)
        engineer = User.objects.create_user("eng", password=STRONG, role=engineer_role)
        self.assertTrue(admin_user.has_platform_permission("accounts.manage_users"))
        self.assertTrue(admin_user.has_platform_permission("settings.manage"))
        self.assertFalse(engineer.has_platform_permission("accounts.manage_users"))
        self.assertTrue(engineer.has_platform_permission("executions.run"))

    def test_report_viewer_is_read_only(self):
        viewer_role = Role.objects.get(slug="report_viewer")
        viewer = User.objects.create_user("viewer1", password=STRONG, role=viewer_role)
        self.assertTrue(viewer.has_platform_permission("reports.download"))
        self.assertFalse(viewer.has_platform_permission("executions.run"))


class AuthPageTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        role = Role.objects.get(slug="testing_engineer")
        User.objects.create_user("eng", password=STRONG, role=role)

    def test_login_page_renders(self):
        resp = self.client.get(reverse("login"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Sign in")

    def test_anonymous_dashboard_redirects_to_login(self):
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("login"), resp.url)

    def test_login_success_and_wrong_password(self):
        resp = self.client.post(reverse("login"), {"username": "eng", "password": "wrong-password"})
        self.assertEqual(resp.status_code, 200)  # form re-rendered with errors
        self.assertContains(resp, "Invalid username or password")
        resp = self.client.post(reverse("login"), {"username": "eng", "password": STRONG})
        self.assertRedirects(resp, reverse("dashboard"))

    def test_dashboard_renders_for_engineer(self):
        self.client.force_login(User.objects.get(username="eng"))
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "No measured executions yet")


class UserAdminApiTests(TestCase):
    def setUp(self):
        call_command("seed_roles", verbosity=0)
        admin_role = Role.objects.get(slug="admin")
        eng_role = Role.objects.get(slug="testing_engineer")
        self.admin = User.objects.create_user("admin1", password=STRONG, role=admin_role)
        self.engineer = User.objects.create_user("eng", password=STRONG, role=eng_role)
        self.target = User.objects.create_user("target1", password=STRONG, role=eng_role)

    def test_me_envelope(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("api-accounts-me"))
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["data"]["username"], "admin1")
        self.assertIn("accounts.manage_users", payload["data"]["permission_codenames"])

    def test_engineer_cannot_toggle_users_403(self):
        self.client.force_login(self.engineer)
        resp = self.client.post(reverse("api-accounts-user-toggle-active", args=[self.target.pk]))
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(resp.json()["success"])

    def test_admin_toggles_and_audit_written(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("api-accounts-user-toggle-active", args=[self.target.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()["data"]["is_active"])
        self.target.refresh_from_db()
        self.assertFalse(self.target.is_active)
        self.assertTrue(AuditLog.objects.filter(action="user.toggled_active").exists())

    def test_cannot_deactivate_self(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse("api-accounts-user-toggle-active", args=[self.admin.pk]))
        self.assertEqual(resp.status_code, 400)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_user_list_page_requires_permission(self):
        self.client.force_login(self.engineer)
        resp = self.client.get(reverse("platform-user-list"))
        self.assertEqual(resp.status_code, 403)
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("platform-user-list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "target1")


class PlatformUserEditTests(TestCase):
    """Edit page from the Platform Users list: set login username + password."""

    def setUp(self):
        call_command("seed_roles", verbosity=0)
        self.admin_role = Role.objects.get(slug="admin")
        self.eng_role = Role.objects.get(slug="testing_engineer")
        self.admin = User.objects.create_user("admin1", password=STRONG, role=self.admin_role)
        self.engineer = User.objects.create_user("eng", password=STRONG, role=self.eng_role)
        self.target = User.objects.create_user("target1", password=STRONG, role=self.eng_role)

    def _post_edit(self, user, **overrides):
        data = {
            "username": user.username, "email": user.email,
            "first_name": user.first_name, "last_name": user.last_name,
            "phone": user.phone, "role": str(user.role_id or self.eng_role.pk),
            "password1": "", "password2": "",
        }
        data.update(overrides)
        return self.client.post(reverse("platform-user-edit", args=[user.pk]), data)

    def test_list_page_shows_edit_link_and_edit_page_renders(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("platform-user-list"))
        self.assertContains(resp, f"/administration/users/{self.target.pk}/edit/")
        self.assertContains(resp, "Edit")
        resp = self.client.get(reverse("platform-user-edit", args=[self.target.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Edit Platform User")
        self.assertContains(resp, "target1")
        self.assertContains(resp, "New password")

    def test_admin_sets_new_username_and_password(self):
        self.client.force_login(self.admin)
        resp = self._post_edit(self.target, username="target-renamed",
                               email="new@example.com", first_name="New",
                               password1="Engineer#2027z", password2="Engineer#2027z")
        self.assertRedirects(resp, reverse("platform-user-list"))
        self.target.refresh_from_db()
        self.assertEqual(self.target.username, "target-renamed")
        self.assertEqual(self.target.email, "new@example.com")
        self.assertEqual(self.target.first_name, "New")
        self.assertFalse(self.target.check_password(STRONG))
        self.assertTrue(self.target.check_password("Engineer#2027z"))
        self.assertTrue(self.client.login(username="target-renamed", password="Engineer#2027z"))
        audit = AuditLog.objects.filter(action="user.updated").get()
        self.assertEqual(audit.metadata["old_username"], "target1")
        self.assertTrue(audit.metadata["password_changed"])
        self.assertNotIn("Engineer#2027z", audit.message)

    def test_blank_password_keeps_current_password(self):
        self.client.force_login(self.admin)
        resp = self._post_edit(self.target, username="target1", first_name="Kept")
        self.assertRedirects(resp, reverse("platform-user-list"))
        self.target.refresh_from_db()
        self.assertEqual(self.target.first_name, "Kept")
        self.assertTrue(self.target.check_password(STRONG))

    def test_username_collision_rejected(self):
        self.client.force_login(self.admin)
        resp = self._post_edit(self.target, username="eng")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "already exists")
        self.target.refresh_from_db()
        self.assertEqual(self.target.username, "target1")

    def test_weak_or_mismatched_password_rejected(self):
        self.client.force_login(self.admin)
        resp = self._post_edit(self.target, password1="weak", password2="weak")
        self.assertEqual(resp.status_code, 200)
        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password(STRONG))
        resp = self._post_edit(self.target, password1="Engineer#2027z", password2="Engineer#2028z")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "didn")
        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password(STRONG))

    def test_engineer_without_manage_users_cannot_edit_403(self):
        self.client.force_login(self.engineer)
        resp = self.client.get(reverse("platform-user-edit", args=[self.target.pk]))
        self.assertEqual(resp.status_code, 403)
        resp = self._post_edit(self.target, username="hacked")
        self.assertEqual(resp.status_code, 403)
        self.target.refresh_from_db()
        self.assertEqual(self.target.username, "target1")

    def test_non_superuser_admin_cannot_edit_superuser_403(self):
        superuser = User.objects.create_user("root1", password=STRONG, role=self.eng_role)
        superuser.is_superuser = True
        superuser.save(update_fields=["is_superuser"])
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("platform-user-edit", args=[superuser.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_self_edit_keeps_session_and_new_login_works(self):
        self.client.force_login(self.admin)
        resp = self._post_edit(self.admin, username="admin-renamed",
                               password1="Manager#2027y", password2="Manager#2027y")
        self.assertRedirects(resp, reverse("platform-user-list"))
        # Still signed in (session auth hash refreshed), topbar shows new name.
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "admin-renamed")
        self.client.logout()
        self.assertTrue(self.client.login(username="admin-renamed", password="Manager#2027y"))


class SelfPasswordChangeTests(TestCase):
    """Account ▸ Change Password for any signed-in user (no admin rights needed)."""

    def setUp(self):
        call_command("seed_roles", verbosity=0)
        role = Role.objects.get(slug="testing_engineer")
        self.engineer = User.objects.create_user("eng", password=STRONG, role=role)

    def test_change_password_success_and_login_with_new(self):
        self.client.force_login(self.engineer)
        resp = self.client.get(reverse("dashboard"))
        self.assertContains(resp, "Change Password")
        resp = self.client.get(reverse("password_change"))
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(reverse("password_change"), {
            "old_password": STRONG,
            "new_password1": "Engineer#2029q", "new_password2": "Engineer#2029q",
        })
        self.assertRedirects(resp, reverse("password_change_done"))
        self.engineer.refresh_from_db()
        self.assertTrue(self.engineer.check_password("Engineer#2029q"))
        self.client.logout()
        self.assertTrue(self.client.login(username="eng", password="Engineer#2029q"))

    def test_wrong_current_password_rejected(self):
        self.client.force_login(self.engineer)
        resp = self.client.post(reverse("password_change"), {
            "old_password": "not-the-password",
            "new_password1": "Engineer#2029q", "new_password2": "Engineer#2029q",
        })
        self.assertEqual(resp.status_code, 200)
        self.engineer.refresh_from_db()
        self.assertTrue(self.engineer.check_password(STRONG))


class PasswordValidatorTests(TestCase):
    def test_complexity_validator(self):
        from django.core.exceptions import ValidationError

        from modules.accounts.validators import PlatformPasswordValidator

        validator = PlatformPasswordValidator()
        validator.validate("Engineer#2026x")  # ok
        with self.assertRaises(ValidationError):
            validator.validate("engineer2026")  # no upper/special
