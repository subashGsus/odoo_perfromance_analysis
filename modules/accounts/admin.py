from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import Permission, Role

admin.site.register(Permission)
admin.site.register(Role)


@admin.register(get_user_model())
class ApplicationUserAdmin(DjangoUserAdmin):
    list_display = ("username", "email", "role", "is_active", "is_staff")
    fieldsets = DjangoUserAdmin.fieldsets + (
        ("Platform", {"fields": ("role", "phone", "must_change_password")}),
    )
