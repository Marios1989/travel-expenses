from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin

from .audit import diff, log_action, snapshot
from .models import (
    AdvancePayment, AuditLog, Category, CompanySettings, Expense,
    Project, Trip, User,
)

ADMIN_COMMENT = 'Από το Django admin'


class AuditedAdminMixin:
    """Κάθε δημιουργία ή αλλαγή από το admin γράφεται στο ιστορικό (πριν/μετά)."""
    audit_fields = None  # αν μείνει None, καταγράφονται όλα τα πεδία του μοντέλου

    def _audit_field_names(self, obj):
        if self.audit_fields:
            return list(self.audit_fields)
        return [f.name for f in obj._meta.concrete_fields if not f.primary_key]

    def save_model(self, request, obj, form, change):
        names = self._audit_field_names(obj)
        before = {}
        if change:
            # Από τη βάση: το obj έχει ήδη τις νέες τιμές της φόρμας
            before = snapshot(type(obj).objects.get(pk=obj.pk), names)
        super().save_model(request, obj, form, change)
        changes = diff(before, snapshot(obj, names))
        if change and not changes:
            return
        verb = 'Αλλαγή' if change else 'Δημιουργία'
        log_action(
            request.user, f'{verb} από admin: {obj._meta.verbose_name}',
            obj, changes, ADMIN_COMMENT,
        )


class DeactivateMixin:
    """Χωρίς διαγραφή. Στη θέση της: Απενεργοποίηση / Ενεργοποίηση."""
    actions = ['deactivate_selected', 'activate_selected']

    def has_delete_permission(self, request, obj=None):
        return False

    def _set_active(self, request, queryset, value):
        changed = skipped = 0
        for obj in queryset.exclude(is_active=value):
            if not value and isinstance(obj, User) and (
                obj.pk == request.user.pk
                or (obj.is_superuser and not request.user.is_superuser)
            ):
                skipped += 1
                continue
            obj.is_active = value
            obj.save(update_fields=['is_active'])
            verb = 'Ενεργοποίηση' if value else 'Απενεργοποίηση'
            log_action(
                request.user, f'{verb} από admin: {obj._meta.verbose_name}', obj,
                {'is_active': {'before': not value, 'after': value}}, ADMIN_COMMENT,
            )
            changed += 1
        if changed:
            word = 'Ενεργοποιήθηκαν' if value else 'Απενεργοποιήθηκαν'
            self.message_user(request, f'{word} {changed} εγγραφές.', messages.SUCCESS)
        if skipped:
            self.message_user(
                request,
                f'Παραλείφθηκαν {skipped} λογαριασμοί (ο δικός σας ή superuser).',
                messages.WARNING,
            )

    @admin.action(description='Απενεργοποίηση επιλεγμένων')
    def deactivate_selected(self, request, queryset):
        self._set_active(request, queryset, False)

    @admin.action(description='Ενεργοποίηση επιλεγμένων')
    def activate_selected(self, request, queryset):
        self._set_active(request, queryset, True)


@admin.register(User)
class CustomUserAdmin(AuditedAdminMixin, DeactivateMixin, UserAdmin):
    fieldsets = UserAdmin.fieldsets + (('Ρόλος', {'fields': ('role',)}),)
    add_fieldsets = UserAdmin.add_fieldsets + (('Ρόλος', {'fields': ('role',)}),)
    list_display = ('username', 'email', 'role', 'is_active')
    list_filter = UserAdmin.list_filter + ('role',)
    audit_fields = [
        'username', 'first_name', 'last_name', 'email',
        'role', 'is_active', 'is_staff', 'is_superuser',
    ]


@admin.register(Project)
class ProjectAdmin(AuditedAdminMixin, DeactivateMixin, admin.ModelAdmin):
    list_display = ('code', 'name', 'grant_agreement', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('code', 'name', 'grant_agreement')


@admin.register(Category)
class CategoryAdmin(AuditedAdminMixin, DeactivateMixin, admin.ModelAdmin):
    list_display = ('name', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name',)


@admin.register(Trip)
class TripAdmin(AuditedAdminMixin, DeactivateMixin, admin.ModelAdmin):
    list_display = ('code', 'title', 'project', 'traveler', 'start_date', 'end_date', 'status', 'is_active')
    list_filter = ('status', 'project', 'is_active')
    search_fields = ('code', 'title')
    readonly_fields = ('code', 'status')


@admin.register(Expense)
class ExpenseAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ('trip', 'traveler', 'category', 'date', 'amount_display', 'status')
    list_filter = ('status', 'trip', 'category')
    list_select_related = ('trip', 'trip__traveler', 'category')
    # Εγκρίσεις και ποσά αλλάζουν μόνο μέσα από την εφαρμογή
    readonly_fields = (
        'trip','status', 'is_approved', 'amount_in_currency', 'currency',
        'exchange_rate', 'corporate_paid', 'traveler_paid',
    )

    @admin.display(description='Ταξιδιώτης', ordering='trip__traveler__username')
    def traveler(self, obj):
        return obj.trip.traveler

    @admin.display(description='Ποσό')
    def amount_display(self, obj):
        return f'{obj.amount_in_currency} {obj.currency}'

    def has_add_permission(self, request):
        return False  # τα έξοδα δημιουργούνται από την εφαρμογή, με τους κανόνες της

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AdvancePayment)
class AdvancePaymentAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ('trip', 'amount', 'date', 'reference')
    list_filter = ('trip',)

    def has_delete_permission(self, request, obj=None):
        return False  # η διαγραφή γίνεται από την εφαρμογή, όπου καταγράφεται


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('timestamp', 'user', 'action', 'comment')
    list_filter = ('user',)
    search_fields = ('action', 'comment', 'changes')
    ordering = ('-timestamp',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CompanySettings)
class CompanySettingsAdmin(AuditedAdminMixin, admin.ModelAdmin):
    list_display = ('name', 'vat_number')

    def has_add_permission(self, request):
        return not CompanySettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


# Το Settlement δεν εμφανίζεται στο admin μέχρι τη φάση του τελικού ελέγχου.