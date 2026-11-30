from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import (
    User, Project, Category, AuditLog,
    Trip, Expense, AdvancePayment, Settlement,
)


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (('Ρόλος', {'fields': ('role',)}),)
    add_fieldsets = UserAdmin.add_fieldsets + (('Ρόλος', {'fields': ('role',)}),)
    list_display = ('username', 'email', 'role', 'is_active')


admin.site.register(Project)
admin.site.register(Category)
admin.site.register(AuditLog)
admin.site.register(Trip)
admin.site.register(Expense)
admin.site.register(AdvancePayment)
admin.site.register(Settlement)
