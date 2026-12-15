from decimal import Decimal, ROUND_HALF_UP

from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.core.exceptions import ValidationError
from django.db import models

class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        # Ο λογαριασμός διαχειριστή είναι πάντα manager, όχι ταξιδιώτης
        extra_fields.setdefault('role', 'manager')
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    ROLE_CHOICES = (
        ('traveler', 'Ταξιδιώτης'),
        ('manager', 'Διαχειριστής / Εγκριτής'),
    )
    role = models.CharField('Ρόλος', max_length=20, choices=ROLE_CHOICES, default='traveler')
    is_active = models.BooleanField('Ενεργός', default=True)

    objects = UserManager()

    def save(self, *args, **kwargs):
        # Ο ταξιδιώτης δεν μπορεί να είναι staff ή superuser
        if self.role == 'traveler' and (self.is_staff or self.is_superuser):
            self.is_staff = False
            self.is_superuser = False
            update_fields = kwargs.get('update_fields')
            if update_fields is not None:
                kwargs['update_fields'] = set(update_fields) | {'is_staff', 'is_superuser'}
        super().save(*args, **kwargs)    


class Project(models.Model):
    code = models.CharField('Κωδικός', max_length=50, unique=True)
    name = models.CharField('Όνομα', max_length=255)
    grant_agreement = models.CharField('Grant Agreement', max_length=100, blank=True, null=True)
    is_active = models.BooleanField('Ενεργό', default=True)

    class Meta:
        verbose_name = 'Έργο'
        verbose_name_plural = 'Έργα'

    def __str__(self):
        if self.grant_agreement:
            return f"{self.code} – {self.name} (GA {self.grant_agreement})"
        return f"{self.code} – {self.name}"


class Category(models.Model):
    name = models.CharField('Όνομα', max_length=100, unique=True)
    is_active = models.BooleanField('Ενεργή', default=True)

    class Meta:
        verbose_name = 'Κατηγορία εξόδου'
        verbose_name_plural = 'Κατηγορίες εξόδων'

    def __str__(self):
        return self.name


class AuditLog(models.Model):
    user = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='Χρήστης'
    )
    timestamp = models.DateTimeField('Ώρα', auto_now_add=True)
    action = models.CharField('Ενέργεια', max_length=255)
    changes = models.TextField('Αλλαγές', blank=True, null=True)
    comment = models.TextField('Σχόλιο', blank=True, null=True)

    class Meta:
        verbose_name = 'Εγγραφή ιστορικού'
        verbose_name_plural = 'Ιστορικό ενεργειών'

    def __str__(self):
        return f"[{self.timestamp}] {self.user}: {self.action}"


class Expense(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Σε εκκρεμότητα'),
        ('APPROVED', 'Εγκρίθηκε'),
        ('REJECTED', 'Απορρίφθηκε'),
    ]
    trip = models.ForeignKey(
        'Trip', on_delete=models.CASCADE, related_name='expenses', verbose_name='Ταξίδι'
    )
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, verbose_name='Κατηγορία'
    )
    date = models.DateField('Ημερομηνία')

    amount_in_currency = models.DecimalField(
        'Ποσό στο νόμισμα συναλλαγής', max_digits=12, decimal_places=2
    )
    currency = models.CharField('Νόμισμα', max_length=3, default='EUR')
    exchange_rate = models.DecimalField(
        'Ισοτιμία', max_digits=10, decimal_places=6, default=Decimal('1.000000')
    )
    corporate_paid = models.DecimalField(
        'Πληρώθηκε από εταιρεία (EUR)', max_digits=12, decimal_places=2, default=Decimal('0.00')
    )
    traveler_paid = models.DecimalField(
        'Πληρώθηκε από ταξιδιώτη (EUR)', max_digits=12, decimal_places=2, default=Decimal('0.00')
    )

    description = models.TextField('Περιγραφή', blank=True, null=True)
    rejection_reason = models.TextField('Λόγος απόρριψης', blank=True, null=True)
    is_active = models.BooleanField('Ενεργό', default=True)
    status = models.CharField('Κατάσταση', max_length=10, choices=STATUS_CHOICES, default='PENDING')
    is_approved = models.BooleanField('Εγκεκριμένο', default=False)

    class Meta:
        verbose_name = 'Έξοδο'
        verbose_name_plural = 'Έξοδα'

    def clean(self):
        super().clean()
        errors = []

        if self.trip_id and self.date:  # type: ignore
            if self.trip.start_date and self.trip.end_date:
                if not (self.trip.start_date <= self.date <= self.trip.end_date):
                    errors.append(
                        f"Σφάλμα: Η ημερομηνία εξόδου ({self.date.strftime('%d/%m/%Y')}) "
                        f"βρίσκεται εκτός των ημερομηνιών του ταξιδιού "
                        f"({self.trip.start_date.strftime('%d/%m/%Y')} έως "
                        f"{self.trip.end_date.strftime('%d/%m/%Y')})."
                    )

        if self.amount_in_currency is not None:
            total = self.calculate_total()
            paid = (self.corporate_paid or Decimal('0.00')) + (self.traveler_paid or Decimal('0.00'))
            if total != paid:
                errors.append(
                    f"Εταιρεία + ταξιδιώτης = {paid:.2f} €, ενώ το ποσό σε EUR "
                    f"είναι {total:.2f} €. Τα δύο ποσά πρέπει να ταυτίζονται."
                )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.is_approved = (self.status == 'APPROVED')
        super().save(*args, **kwargs)

    def calculate_total(self):
        rate = self.exchange_rate if self.exchange_rate and self.exchange_rate > 0 else Decimal('1')
        if self.currency == 'EUR':
            eur_amount = self.amount_in_currency
        else:
            eur_amount = self.amount_in_currency / rate
        return eur_amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    def __str__(self):
        return f"{self.date} - {self.category}: {self.amount_in_currency} {self.currency}"


class AdvancePayment(models.Model):
    trip = models.ForeignKey(
        'Trip', on_delete=models.CASCADE, related_name='advances', verbose_name='Ταξίδι'
    )
    amount = models.DecimalField('Ποσό (EUR)', max_digits=12, decimal_places=2)
    date = models.DateField('Ημερομηνία')
    reference = models.CharField('Αναφορά', max_length=100, blank=True, null=True)

    class Meta:
        verbose_name = 'Προκαταβολή'
        verbose_name_plural = 'Προκαταβολές'

    def __str__(self):
        return f"Προκαταβολή {self.amount} € για {self.trip}"


class Trip(models.Model):
    STATUS_CHOICES = (
        ('draft', 'Πρόχειρο'),
        ('submitted', 'Υποβλήθηκε'),
        ('approved', 'Εγκρίθηκε'),
        ('rejected', 'Απορρίφθηκε'),
        ('closed', 'Ολοκληρώθηκε'),
    )
    code = models.CharField('Κωδικός', max_length=50, unique=True, blank=True, editable=False)
    title = models.CharField('Τίτλος', max_length=255)
    traveler = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name='trips', verbose_name='Ταξιδιώτης'
    )
    project = models.ForeignKey(
        Project, on_delete=models.PROTECT, related_name='trips', verbose_name='Έργο'
    )
    start_date = models.DateField('Έναρξη')
    end_date = models.DateField('Λήξη')
    status = models.CharField('Κατάσταση', max_length=20, choices=STATUS_CHOICES, default='draft')
    is_active = models.BooleanField('Ενεργό', default=True)

    class Meta:
        verbose_name = 'Ταξίδι'
        verbose_name_plural = 'Ταξίδια'

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = self._generate_code()
        super().save(*args, **kwargs)

    def _generate_code(self):
        prefix = f"TRV-{self.start_date.year}-"
        last = (
            Trip.objects.filter(code__startswith=prefix)
            .order_by('-code')
            .values_list('code', flat=True)
            .first()
        )
        number = int(last.rsplit('-', 1)[1]) + 1 if last else 1
        return f"{prefix}{number:04d}"

    def __str__(self):
        return f"{self.code} - {self.title}"


class Settlement(models.Model):
    trip = models.OneToOneField(
        Trip, on_delete=models.CASCADE, related_name='settlement', verbose_name='Ταξίδι'
    )
    calculated_balance = models.DecimalField(
        'Υπολογισμένο υπόλοιπο', max_digits=12, decimal_places=2, default=Decimal('0.00')
    )
    already_paid_refunds = models.DecimalField(
        'Ήδη καταβληθείσες επιστροφές', max_digits=12, decimal_places=2, default=Decimal('0.00')
    )
    final_payable = models.DecimalField(
        'Τελικό πληρωτέο', max_digits=12, decimal_places=2, default=Decimal('0.00')
    )
    is_closed = models.BooleanField('Κλειστή', default=False)

    class Meta:
        verbose_name = 'Εκκαθάριση'
        verbose_name_plural = 'Εκκαθαρίσεις'

    def __str__(self):
        return f"Εκκαθάριση {self.trip} - Υπόλοιπο: {self.calculated_balance}"


class CompanySettings(models.Model):
    """Στοιχεία εταιρείας (μία μόνο εγγραφή), για το PDF αργότερα."""
    name = models.CharField('Επωνυμία', max_length=255, default='Catalink Ltd')
    vat_number = models.CharField('ΑΦΜ', max_length=20, blank=True)

    class Meta:
        verbose_name = 'Στοιχεία εταιρείας'
        verbose_name_plural = 'Στοιχεία εταιρείας'

    def save(self, *args, **kwargs):
        # Πάντα η ίδια εγγραφή: δεν γίνεται να υπάρξει δεύτερη
        self.pk = 1
        kwargs['force_insert'] = False
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1, defaults={'name': 'Catalink Ltd'})
        return obj

    def __str__(self):
        return self.name