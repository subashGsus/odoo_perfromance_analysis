"""Accounts page + auth URLs. Django auth views with platform templates."""
from django.contrib.auth import views as auth_views
from django.urls import path

from modules.accounts.views.pages import (
    PlatformUserCreateView,
    PlatformUserEditView,
    PlatformUserListView,
    RoleListView,
)

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(template_name="authentication/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("password-reset/", auth_views.PasswordResetView.as_view(template_name="authentication/password_reset.html"), name="password_reset"),
    path("password-reset/done/", auth_views.PasswordResetDoneView.as_view(template_name="authentication/password_reset_done.html"), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(template_name="authentication/password_reset_confirm.html"), name="password_reset_confirm"),
    path("reset/done/", auth_views.PasswordResetCompleteView.as_view(template_name="authentication/password_reset_complete.html"), name="password_reset_complete"),
    path("change-password/", auth_views.PasswordChangeView.as_view(template_name="authentication/password_change.html"), name="password_change"),
    path("change-password/done/", auth_views.PasswordChangeDoneView.as_view(template_name="authentication/password_change_done.html"), name="password_change_done"),
    path("administration/users/", PlatformUserListView.as_view(), name="platform-user-list"),
    path("administration/users/new/", PlatformUserCreateView.as_view(), name="platform-user-create"),
    path("administration/users/<uuid:pk>/edit/", PlatformUserEditView.as_view(), name="platform-user-edit"),
    path("administration/roles/", RoleListView.as_view(), name="platform-role-list"),
]
