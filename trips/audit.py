import json
from decimal import Decimal

from .models import AuditLog

EXPENSE_STATUS_FIELDS = ['status', 'is_approved']
ADVANCE_FIELDS = ['amount', 'date', 'reference']
PROJECT_FIELDS = ['code', 'name', 'grant_agreement', 'is_active']
CATEGORY_FIELDS = ['name', 'is_active']
TRIP_FIELDS = ['code', 'title', 'project', 'traveler', 'start_date', 'end_date']
COMPANY_FIELDS = ['name', 'vat_number']
AMOUNT_FIELDS = ['amount_in_currency', 'currency', 'exchange_rate', 'corporate_paid', 'traveler_paid']
EXPENSE_FIELDS = [
    'category', 'date', 'amount_in_currency', 'currency', 'exchange_rate',
    'corporate_paid', 'traveler_paid', 'description', 'status',
]


def _plain(value):
    """Τιμή έτοιμη για αποθήκευση και σύγκριση ('50.00' και '50' θεωρούνται ίδια)."""
    if value is None or value == '':
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        return format(value.normalize(), 'f')
    return str(value)


def snapshot(obj, fields):
    """Οι τρέχουσες τιμές των πεδίων, για σύγκριση πριν/μετά."""
    return {name: _plain(getattr(obj, name)) for name in fields}


def diff(before, after):
    """Μόνο τα πεδία που άλλαξαν: {πεδίο: {'before': ..., 'after': ...}}."""
    names = list(before) + [n for n in after if n not in before]
    return {
        n: {'before': before.get(n), 'after': after.get(n)}
        for n in names
        if before.get(n) != after.get(n)
    }


def log_action(user, action, obj=None, changes=None, comment=''):
    """Γράφει μία εγγραφή στο ιστορικό: χρήστης, ώρα (αυτόματα), ενέργεια, αλλαγές, σχόλιο."""
    if obj is not None:
        action = f"{action} [{obj._meta.model_name} #{obj.pk}]"
    AuditLog.objects.create(
        user=user if getattr(user, 'is_authenticated', False) else None,
        action=action[:255],
        changes=json.dumps(changes, ensure_ascii=False) if changes else None,
        comment=comment or None,
    )