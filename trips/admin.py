from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import (
    User, Project, Category, AuditLog,
    Trip, Expense, AdvancePayment, Settlement,CompanySettings,
)

@admin.register(CompanySettings)
class CompanySettingsAdmin(admin.ModelAdmin):
    list_display = ('name', 'vat_number')

    def has_add_permission(self, request):
        return not CompanySettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (('Ρόλος', {'fields': ('role',)}),)
    add_fieldsets = UserAdmin.add_fieldsets + (('Ρόλος', {'fields': ('role',)}),)
    list_display = ('username', 'email', 'role', 'is_active')


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'grant_agreement', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('code', 'name', 'grant_agreement')


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    list_display = ('code', 'title', 'project', 'traveler', 'start_date', 'end_date', 'status')
    list_filter = ('status', 'project')
    search_fields = ('code', 'title')
    readonly_fields = ('code',)


admin.site.register(Category)
admin.site.register(AuditLog)
admin.site.register(Expense)
admin.site.register(AdvancePayment)
admin.site.register(Settlement)