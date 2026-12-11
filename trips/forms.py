from django import forms
from django.db.models import Q
from .models import Trip, Expense, AdvancePayment, Project,Category,User, CompanySettings
from decimal import Decimal

class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = [
            'category', 'date', 'amount_in_currency', 'currency', 
            'exchange_rate', 'corporate_paid', 'traveler_paid', 'description'
        ]
        widgets = {
            'date': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}),
            'category': forms.Select(attrs={'class': 'form-control'}),
            'amount_in_currency': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'currency': forms.TextInput(attrs={'class': 'form-control'}),
            'exchange_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.000001'}),
            'corporate_paid': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'traveler_paid': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
        labels = {
            'category': 'Κατηγορία εξόδου',
            'date': 'Ημερομηνία εξόδου',
            'amount_in_currency': 'Ποσό στο νόμισμα συναλλαγής',
            'currency': 'Νόμισμα (π.χ. EUR, USD)',
            'exchange_rate': 'Ισοτιμία (μονάδες ξένου νομίσματος ανά 1 EUR)',
            'corporate_paid': 'Πληρώθηκε από εταιρεία (EUR)',
            'traveler_paid': 'Πληρώθηκε από ταξιδιώτη (EUR)',
            'description': 'Περιγραφή / Σημειώσεις',
            }
        help_texts = {
            'exchange_rate': 'Πόσες μονάδες ξένου νομίσματος αντιστοιχούν σε 1 EUR (για EUR βάλε 1).',
        }
    def __init__(self, *args, is_manager=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.is_manager = is_manager
        # Μόνο ενεργές κατηγορίες. Σε υπάρχον έξοδο κρατιέται και η δική του,
        # ακόμα κι αν έχει απενεργοποιηθεί αργότερα.
        self.fields['category'].queryset = Category.objects.filter(
            Q(is_active=True) | Q(pk=self.instance.category_id)
        )
        trip = self.instance.trip if self.instance.trip_id else None
        if trip:
            self.fields['date'].widget.attrs['min'] = trip.start_date.isoformat()
            self.fields['date'].widget.attrs['max'] = trip.end_date.isoformat()
            if self.initial.get('date') is None:
                self.initial['date'] = trip.start_date
        if not is_manager:
            # Τα ποσά πληρωμής τα ορίζει ο manager. Ο ταξιδιώτης δεν τα βλέπει.
            del self.fields['corporate_paid']
            del self.fields['traveler_paid']

    def clean(self):
        cleaned = super().clean()
        if not self.is_manager:
            amount = cleaned.get('amount_in_currency')
            currency = cleaned.get('currency')
            rate = cleaned.get('exchange_rate')
            if amount is not None and currency and rate is not None:
                total = Expense(
                    amount_in_currency=amount, currency=currency, exchange_rate=rate
                ).calculate_total()
                corporate = self.instance.corporate_paid or Decimal('0.00')
                if total < corporate:
                    raise forms.ValidationError(
                        f'Το ποσό δεν μπορεί να είναι μικρότερο από όσο έχει '
                        f'πληρώσει η εταιρεία ({corporate:.2f} €).'
                    )
                self.instance.traveler_paid = total - corporate
        return cleaned


class AdvancePaymentForm(forms.ModelForm):
    class Meta:
        model = AdvancePayment
        fields = ['amount', 'date', 'reference']
        widgets = {
            'date': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'class': 'form-control'}),
            'amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'reference': forms.TextInput(attrs={'class': 'form-control'}),
        }
class TripForm(forms.ModelForm):
    class Meta:
        model = Trip
        fields = ['title', 'project', 'traveler', 'start_date', 'end_date']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'project': forms.Select(attrs={'class': 'form-select'}),
            'traveler': forms.Select(attrs={'class': 'form-select'}),
            'start_date': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'end_date': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
        }

    def __init__(self, *args, can_choose_traveler=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['project'].queryset = Project.objects.filter(is_active=True)
        if can_choose_traveler:
            self.fields['traveler'].queryset = User.objects.filter(is_active=True)
        else:
            del self.fields['traveler']

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get('start_date'), cleaned.get('end_date')
        if start and end and end < start:
            raise forms.ValidationError(
                'Η ημερομηνία λήξης δεν μπορεί να είναι πριν από την έναρξη.'
            )
        return cleaned

class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ['code', 'name', 'grant_agreement', 'is_active']
        widgets = {
            'code': forms.TextInput(attrs={'class': 'form-control'}),
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'grant_agreement': forms.TextInput(attrs={'class': 'form-control'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'code': 'Κωδικός έργου',
            'name': 'Πλήρες όνομα έργου',
            'grant_agreement': 'Grant Agreement',
            'is_active': 'Ενεργό',
        }

class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'name': 'Όνομα κατηγορίας',
            'is_active': 'Ενεργή',
        }  

class CompanyForm(forms.ModelForm):
    class Meta:
        model = CompanySettings
        fields = ['name', 'vat_number']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'vat_number': forms.TextInput(attrs={'class': 'form-control'}),
        }
        labels = {
            'name': 'Επωνυμία',
            'vat_number': 'ΑΦΜ',
        }

    def clean_vat_number(self):
        return self.cleaned_data['vat_number'].strip()              