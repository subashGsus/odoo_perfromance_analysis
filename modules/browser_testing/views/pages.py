"""Browser testing pages: result history + run form (runs synchronously, sample-size)."""
from django.views.generic import FormView, ListView

from modules.accounts.views.pages import PermissionPageMixin
from modules.browser_testing.forms import BrowserRunForm
from modules.browser_testing.selectors import list_browser_results
from modules.browser_testing.services.runner import run_browser_test


class BrowserTestListView(PermissionPageMixin, ListView):
    template_name = "browser_testing/list.html"
    context_object_name = "results"
    paginate_by = 20
    required_permission = "executions.view"

    def get_queryset(self):
        return list_browser_results(environment_id=self.request.GET.get("environment", ""),
                                    status=self.request.GET.get("status", ""))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["run_form"] = BrowserRunForm()
        context["can_run"] = self.request.user.has_platform_permission("browser.run")
        context["breadcrumbs"] = [("Home", "/"), ("Browser Tests", None)]
        return context


class BrowserRunView(PermissionPageMixin, FormView):
    template_name = "browser_testing/list.html"
    form_class = BrowserRunForm
    required_permission = "browser.run"

    def form_valid(self, form):
        data = form.cleaned_data
        paths = [p.strip() for p in (data.get("navigate_paths") or "").split(",") if p.strip()]
        try:
            row = run_browser_test(
                self.request.user, data["environment"], test_user=data.get("test_user"),
                browser_name=data["browser"], headless=bool(data.get("headless")),
                attempt_login=bool(data.get("attempt_login")),
                navigate_paths=paths or ["/web"], request=self.request)
        except ValueError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        context = self.get_context_data(form=form)
        context["last_result"] = row
        context["results"] = list_browser_results()[:20]
        return self.render_to_response(context)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("results", list_browser_results()[:20])
        context["can_run"] = True
        context["breadcrumbs"] = [("Home", "/"), ("Browser Tests", None)]
        return context
