"""Accounts pages (TemplateViews): platform user admin + role matrix.

Auth pages (login/logout/password reset) are Django auth views wired in
modules/accounts/urls.py with our templates. Page-level permission checks
mirror the API checks (has_platform_permission).
"""
from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.urls import reverse_lazy
from django.views.generic import FormView, ListView, UpdateView

from modules.accounts.forms import PlatformUserCreationForm, PlatformUserEditForm
from modules.accounts.selectors import list_roles_with_permissions, list_users
from modules.accounts.services.users import UserAdminError, create_platform_user, update_platform_user
from modules.core.utils import apply_ordering

User = get_user_model()


class PermissionPageMixin(LoginRequiredMixin):
    required_permission = None

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if self.required_permission and not request.user.has_platform_permission(self.required_permission):
            raise PermissionDenied("You do not have permission to view this page.")
        return super().dispatch(request, *args, **kwargs)


class PlatformUserListView(PermissionPageMixin, ListView):
    template_name = "accounts/user_list.html"
    context_object_name = "users"
    paginate_by = 20
    required_permission = "accounts.manage_users"

    def get_queryset(self):
        qs = list_users(search=self.request.GET.get("q", ""))
        return apply_ordering(qs, ["username", "date_joined", "email"],
                              self.request.GET.get("ordering", ""), "-date_joined")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.request.GET.get("q", "")
        context["breadcrumbs"] = [("Home", "/"), ("Platform Users", None)]
        return context


class PlatformUserCreateView(PermissionPageMixin, FormView):
    template_name = "accounts/user_form.html"
    form_class = PlatformUserCreationForm
    success_url = reverse_lazy("platform-user-list")
    required_permission = "accounts.manage_users"

    def form_valid(self, form):
        data = form.cleaned_data
        create_platform_user(
            self.request.user, username=data["username"], password=data["password1"],
            role=data["role"], email=data.get("email", ""), first_name=data.get("first_name", ""),
            last_name=data.get("last_name", ""), phone=data.get("phone", ""),
            request=self.request,
        )
        messages.success(self.request, f"User '{data['username']}' created.")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["breadcrumbs"] = [("Home", "/"), ("Platform Users", "/administration/users/"), ("New User", None)]
        return context


class PlatformUserEditView(PermissionPageMixin, UpdateView):
    """Edit a platform user from the list page: set the login username and,
    optionally, a new password (blank = keep current password)."""
    model = User
    form_class = PlatformUserEditForm
    template_name = "accounts/user_edit_form.html"
    success_url = reverse_lazy("platform-user-list")
    required_permission = "accounts.manage_users"

    def get_object(self, queryset=None):
        obj = super().get_object(queryset)
        if obj.is_superuser and not self.request.user.is_superuser:
            raise PermissionDenied("Only a superuser can edit a superuser account.")
        return obj

    def form_valid(self, form):
        data = form.cleaned_data
        password = data.get("password1") or None
        try:
            updated = update_platform_user(
                self.request.user, self.object, username=data["username"],
                role=data["role"], email=data.get("email", ""),
                first_name=data.get("first_name", ""), last_name=data.get("last_name", ""),
                phone=data.get("phone", ""), password=password, request=self.request,
            )
        except UserAdminError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else {"__all__": exc.messages}
            for field, errors in detail.items():
                for error in errors:
                    form.add_error(field if field in form.fields else None, error)
            return self.form_invalid(form)
        # Keep the acting admin signed in when they change their own password.
        if password and updated.pk == self.request.user.pk:
            update_session_auth_hash(self.request, updated)
        messages.success(
            self.request,
            f"User '{updated.username}' updated."
            + (" Login password changed — use it on the next sign-in." if password else ""),
        )
        return HttpResponseRedirect(self.get_success_url())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["target_user"] = self.object
        context["breadcrumbs"] = [("Home", "/"), ("Platform Users", "/administration/users/"),
                                  (f"Edit {self.object.username}", None)]
        return context


class RoleListView(PermissionPageMixin, ListView):
    template_name = "accounts/role_list.html"
    context_object_name = "roles"
    required_permission = "accounts.manage_roles"

    def get_queryset(self):
        return list_roles_with_permissions()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["breadcrumbs"] = [("Home", "/"), ("Roles & Permissions", None)]
        return context
