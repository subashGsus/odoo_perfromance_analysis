"""User-group pages: list, create/edit, detail with member picker (POST)."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import FormView, ListView, TemplateView

from modules.accounts.views.pages import PermissionPageMixin
from modules.test_users.selectors import list_test_users
from modules.user_groups.forms import TestUserGroupForm
from modules.user_groups.models import TestUserGroup
from modules.user_groups.selectors import list_groups
from modules.user_groups.services.groups import create_group, set_group_members, update_group


class GroupListView(PermissionPageMixin, ListView):
    template_name = "user_groups/list.html"
    context_object_name = "groups"
    paginate_by = 20
    required_permission = "test_users.view"

    def get_queryset(self):
        return list_groups(search=self.request.GET.get("q", ""))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = self.request.GET.get("q", "")
        context["breadcrumbs"] = [("Home", "/"), ("User Groups", None)]
        return context


class GroupFormView(PermissionPageMixin, FormView):
    template_name = "user_groups/form.html"
    form_class = TestUserGroupForm
    required_permission = "test_users.manage"

    def get_object(self):
        pk = self.kwargs.get("pk")
        return get_object_or_404(TestUserGroup, pk=pk) if pk else None

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        obj = self.get_object()
        if obj is not None:
            kwargs["instance"] = obj
        return kwargs

    def form_valid(self, form):
        data = form.cleaned_data
        obj = self.get_object()
        try:
            if obj is None:
                environment = data.pop("environment")
                self.object = create_group(self.request.user, environment,
                                           request=self.request, **data)
                messages.success(self.request, f"Group '{self.object.name}' created. Add members on its page.")
            else:
                data.pop("environment", None)
                self.object = update_group(self.request.user, obj, data=data, request=self.request)
                messages.success(self.request, f"Group '{obj.name}' updated.")
        except DjangoValidationError as exc:
            for field, msgs in exc.message_dict.items():
                for msg in msgs:
                    form.add_error(field if field in form.fields else None, msg)
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("user-group-detail", args=[self.object.pk])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["group"] = self.get_object()
        context["breadcrumbs"] = [("Home", "/"), ("User Groups", "/user-groups/"),
                                  ("Group", None)]
        return context


class GroupDetailView(PermissionPageMixin, TemplateView):
    template_name = "user_groups/detail.html"
    required_permission = "test_users.view"

    def get_group(self):
        return get_object_or_404(TestUserGroup, pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        group = self.get_group()
        member_ids = set(group.users.values_list("pk", flat=True))
        context["group"] = group
        context["member_ids"] = member_ids
        context["member_count"] = len(member_ids)
        context["all_users"] = list_test_users(environment_id=group.environment_id)
        context["can_manage"] = self.request.user.has_platform_permission("test_users.manage")
        context["breadcrumbs"] = [("Home", "/"), ("User Groups", "/user-groups/"), (group.name, None)]
        return context

    def post(self, request, *args, **kwargs):
        if not request.user.has_platform_permission("test_users.manage"):
            raise PermissionDenied("You do not have permission to change group members.")
        group = self.get_group()
        user_ids = request.POST.getlist("user_ids")
        try:
            set_group_members(request.user, group, user_ids, request=request)
        except DjangoValidationError as exc:
            for msgs in exc.message_dict.values():
                for msg in msgs:
                    messages.error(request, msg)
            return redirect("user-group-detail", pk=group.pk)
        messages.success(request, f"Members updated: {group.users.count()} user(s) in '{group.name}'.")
        return redirect("user-group-detail", pk=group.pk)
