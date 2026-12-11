"""TestUser pages: list, manual create/edit, import wizard, safe CSV export (no passwords)."""
import csv
import io

from django.contrib import messages
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import FormView, ListView, TemplateView

from modules.accounts.views.pages import PermissionPageMixin
from modules.core.utils import apply_ordering
from modules.environments.models import OdooEnvironment
from modules.test_users.forms import TestUserForm, TestUserImportForm
from modules.test_users.models import TestUser, TestUserRole
from modules.test_users.selectors import list_test_users
from modules.test_users.services.importer import ImportFormatError, import_test_users
from modules.test_users.services.users import create_test_user, update_test_user


class TestUserListView(PermissionPageMixin, ListView):
    template_name = "test_users/list.html"
    context_object_name = "test_users"
    paginate_by = 25
    required_permission = "test_users.view"

    def get_queryset(self):
        qs = list_test_users(
            environment_id=self.request.GET.get("environment", ""),
            search=self.request.GET.get("q", ""),
            role=self.request.GET.get("role", ""),
            is_active=(self.request.GET.get("is_active") == "true") if "is_active" in self.request.GET else None,
        )
        return apply_ordering(qs, ["employee_code", "name", "role", "created_at"],
                              self.request.GET.get("ordering", ""), "employee_code")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.request.GET.get("q", "")
        context["environments"] = OdooEnvironment.objects.filter(is_deleted=False).order_by("name")
        context["roles"] = TestUserRole.choices
        context["selected_environment"] = self.request.GET.get("environment", "")
        context["selected_role"] = self.request.GET.get("role", "")
        context["breadcrumbs"] = [("Home", "/"), ("Test Users", None)]
        return context


class TestUserFormView(PermissionPageMixin, FormView):
    template_name = "test_users/form.html"
    form_class = TestUserForm
    required_permission = "test_users.manage"

    def get_object(self):
        pk = self.kwargs.get("pk")
        return get_object_or_404(TestUser, pk=pk) if pk else None

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        obj = self.get_object()
        if obj is not None:
            kwargs["instance"] = obj
        return kwargs

    def form_valid(self, form):
        data = form.cleaned_data
        password = data.pop("password", "")
        obj = self.get_object()
        try:
            if obj is None:
                environment = data.pop("environment")
                self.object = create_test_user(
                    self.request.user, environment, password=password,
                    request=self.request, **data)
                messages.success(self.request, f"Test user {self.object.employee_code} created.")
            else:
                data.pop("environment", None)
                self.object = update_test_user(
                    self.request.user, obj, data=data,
                    password=password or None, request=self.request)
                messages.success(self.request, f"Test user {obj.employee_code} updated.")
        except DjangoValidationError as exc:
            for field, msgs in exc.message_dict.items():
                for msg in msgs:
                    form.add_error(field if field in form.fields else None, msg)
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("test-user-list")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        obj = self.get_object()
        context["test_user"] = obj
        context["breadcrumbs"] = [("Home", "/"), ("Test Users", "/test-users/"),
                                  (obj.employee_code if obj else "New Test User", None)]
        return context


class TestUserImportView(PermissionPageMixin, FormView):
    template_name = "test_users/import.html"
    form_class = TestUserImportForm
    required_permission = "test_users.import"

    def form_valid(self, form):
        uploaded = form.cleaned_data["import_file"]
        environment = form.cleaned_data["environment"]
        context = self.get_context_data(form=form)
        try:
            result = import_test_users(
                self.request.user, environment, uploaded.read(), uploaded.name,
                dry_run=form.cleaned_data["dry_run"], request=self.request,
                source_label=uploaded.name)
        except ImportFormatError as exc:
            form.add_error("import_file", " ".join(exc.messages))
            return self.form_invalid(form)
        context["result"] = result
        if not result["dry_run"]:
            messages.success(
                self.request,
                f"Import finished: {result['created']} created, {result['updated']} updated, "
                f"{len(result['errors'])} row error(s).")
        return self.render_to_response(context)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["breadcrumbs"] = [("Home", "/"), ("Test Users", "/test-users/"), ("Import", None)]
        return context


class TestUserExportView(PermissionPageMixin, TemplateView):
    """CSV export of test-user DIRECTORY data only — passwords are never exported."""
    required_permission = "test_users.view"

    def get(self, request, *args, **kwargs):
        qs = list_test_users(environment_id=request.GET.get("environment", ""))
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["environment", "employee_code", "name", "email", "phone",
                         "odoo_record_id", "username", "role", "department", "company",
                         "branch", "category", "auth_type", "credential_set", "is_active"])
        for user in qs.iterator():
            writer.writerow([user.environment.name, user.employee_code, user.name, user.email,
                             user.phone, user.odoo_record_id, user.username, user.role,
                             user.department, user.company, user.branch, user.category,
                             user.auth_type, user.credential_set, user.is_active])
        response = HttpResponse(buffer.getvalue(), content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="test_users_export.csv"'
        return response
