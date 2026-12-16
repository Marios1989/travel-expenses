from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.core.exceptions import PermissionDenied
from django.http import Http404
from .calculators import calculate_trip_totals
from django.urls import reverse
from django.contrib import messages
from .models import Trip, Expense, AdvancePayment, Project,Category, User, CompanySettings
from .forms import ExpenseForm, AdvancePaymentForm, TripForm, ProjectForm,CategoryForm, CompanyForm
from .audit import (
    log_action, snapshot, diff,
    EXPENSE_STATUS_FIELDS,EXPENSE_FIELDS, ADVANCE_FIELDS, PROJECT_FIELDS, CATEGORY_FIELDS, TRIP_FIELDS,AMOUNT_FIELDS,COMPANY_FIELDS,
)


def _is_manager(user):
    return bool(
        user.is_authenticated
        and (user.is_superuser or getattr(user, 'role', '') == 'manager')
    )


def _get_accessible_trip(user, pk):
    if _is_manager(user):
        return get_object_or_404(Trip, pk=pk)
    return get_object_or_404(Trip, pk=pk, traveler=user)


@login_required
def trip_list(request):
    """Εμφάνιση λίστας ταξιδιών του συνδεδεμένου χρήστη"""
    if _is_manager(request.user):
        trips = Trip.objects.filter(is_active=True)
    else:
        trips = Trip.objects.filter(traveler=request.user, is_active=True)

    return render(request, 'trips/trip_list.html', {'trips': trips})


@login_required
def trip_detail(request, pk):
    """Αναλυτική προβολή ταξιδιού με τα έξοδα και τους υπολογισμούς τους"""
    trip = _get_accessible_trip(request.user, pk)
    totals = calculate_trip_totals(trip)
    balance = totals['balance']
    is_manager = _is_manager(request.user)

    context = {
        'trip': trip,
        'totals': totals,
        'balance': balance,
        'is_manager': is_manager,
        # Ο manager δεν εγκρίνει/απορρίπτει έξοδα του δικού του ταξιδιού
        'can_approve': is_manager and trip.traveler_id != request.user.id,
    }
    return render(request, 'trips/trip_detail.html', context)


@login_required
def add_expense(request, trip_pk):
    """Προσθήκη νέου εξόδου σε συγκεκριμένο ταξίδι"""
    trip = _get_accessible_trip(request.user, trip_pk)
    is_manager = _is_manager(request.user)

    if request.method == 'POST':
        form = ExpenseForm(request.POST, instance=Expense(trip=trip), is_manager=is_manager)
        if form.is_valid():
            expense = form.save()
            log_action(request.user, 'Δημιουργία εξόδου', expense,
                       diff({}, snapshot(expense, EXPENSE_FIELDS)), f'Ταξίδι {trip.code}')
            return redirect('trips:trip_detail', pk=trip.pk)
    else:
        form = ExpenseForm(instance=Expense(trip=trip), is_manager=is_manager)

    return render(request, 'trips/add_expense.html', {'form': form, 'trip': trip})



@login_required
def add_advance(request, trip_pk):
    """Προσθήκη προκαταβολής σε συγκεκριμένο ταξίδι (μόνο manager)"""
    if not _is_manager(request.user):
        raise PermissionDenied

    trip = get_object_or_404(Trip, pk=trip_pk)

    if request.method == 'POST':
        form = AdvancePaymentForm(request.POST)
        if form.is_valid():
            advance = form.save(commit=False)
            advance.trip = trip
            advance.save()
            log_action(request.user, 'Προσθήκη προκαταβολής', advance,
                       diff({}, snapshot(advance, ADVANCE_FIELDS)), f'Ταξίδι {trip.code}')
            return redirect('trips:trip_detail', pk=trip.pk)
    else:
        form = AdvancePaymentForm()

    return render(request, 'trips/add_advance.html', {'form': form, 'trip': trip})


# --- Views για Έξοδα ---

@login_required
def expense_edit(request, pk):
    expense = get_object_or_404(Expense, pk=pk)
    is_manager = _is_manager(request.user)
    if not is_manager and expense.trip.traveler != request.user:
        raise Http404()
    if not is_manager and expense.status != 'PENDING':
        raise PermissionDenied  # εγκεκριμένο ή απορριφθέν: κλειδωμένο για τον ταξιδιώτη

    trip_pk = expense.trip.pk
    before = snapshot(expense, EXPENSE_FIELDS)  # πριν δημιουργηθεί η φόρμα
    if request.method == 'POST':
        form = ExpenseForm(request.POST, instance=expense, is_manager=is_manager)
        if form.is_valid():
            # Μετά το is_valid η instance έχει ήδη τις νέες τιμές της φόρμας
            amounts_changed = bool(diff(
                {name: before[name] for name in AMOUNT_FIELDS},
                snapshot(expense, AMOUNT_FIELDS),
            ))
            reopened = before['status'] == 'APPROVED' and amounts_changed
            if reopened:
                expense.status = 'PENDING'  # το save() μηδενίζει και το is_approved
            form.save()
            changes = diff(before, snapshot(expense, EXPENSE_FIELDS))
            if changes:
                comment = f'Ταξίδι {expense.trip.code}'
                if reopened:
                    comment += ' · Επιστροφή σε εκκρεμότητα λόγω αλλαγής ποσών'
                log_action(request.user, 'Αλλαγή εξόδου', expense, changes, comment)
            if reopened:
                messages.warning(
                    request,
                    'Το έξοδο επέστρεψε σε «Σε εκκρεμότητα», γιατί άλλαξαν τα ποσά. '
                    'Χρειάζεται νέα έγκριση.',
                )
            return redirect('trips:trip_detail', pk=trip_pk)
    else:
        form = ExpenseForm(instance=expense, is_manager=is_manager)

    return render(request, 'trips/add_expense.html', {'form': form, 'trip': expense.trip})


@login_required
def expense_delete(request, pk):
    expense = get_object_or_404(Expense, pk=pk)
    is_manager = _is_manager(request.user)
    if not is_manager and expense.trip.traveler != request.user:
        raise Http404()
    if not is_manager and expense.status != 'PENDING':
        raise PermissionDenied

    trip_pk = expense.trip.pk
    if request.method == 'POST':
        log_action(request.user, 'Διαγραφή εξόδου', expense,
                   diff(snapshot(expense, EXPENSE_FIELDS), {}), f'Ταξίδι {expense.trip.code}')
        expense.delete()
        return redirect('trips:trip_detail', pk=trip_pk)
    return render(request, 'trips/expense_confirm_delete.html', {'expense': expense})


# --- Views για Προκαταβολές ---

@login_required
def advance_edit(request, pk):
    if not _is_manager(request.user):
        raise PermissionDenied

    advance = get_object_or_404(AdvancePayment, pk=pk)
    trip_pk = advance.trip.pk
    before = snapshot(advance, ADVANCE_FIELDS)  # πριν δημιουργηθεί η φόρμα
    if request.method == 'POST':
        form = AdvancePaymentForm(request.POST, instance=advance)
        if form.is_valid():
            form.save()
            changes = diff(before, snapshot(advance, ADVANCE_FIELDS))
            if changes:
                log_action(request.user, 'Αλλαγή προκαταβολής', advance, changes,
                           f'Ταξίδι {advance.trip.code}')
            return redirect('trips:trip_detail', pk=trip_pk)
    else:
        form = AdvancePaymentForm(instance=advance)

    return render(request, 'trips/add_advance.html', {'form': form, 'trip': advance.trip})


@login_required
def advance_delete(request, pk):
    if not _is_manager(request.user):
        raise PermissionDenied

    advance = get_object_or_404(AdvancePayment, pk=pk)
    trip_pk = advance.trip.pk
    if request.method == 'POST':
        # Πριν τη διαγραφή, γιατί μετά χάνεται το id του αντικειμένου
        log_action(request.user, 'Διαγραφή προκαταβολής', advance,
                   diff(snapshot(advance, ADVANCE_FIELDS), {}), f'Ταξίδι {advance.trip.code}')
        advance.delete()
        return redirect('trips:trip_detail', pk=trip_pk)
    return render(request, 'trips/advance_confirm_delete.html', {'advance': advance})



@login_required
@require_POST
def expense_approve(request, pk):
    if not _is_manager(request.user):
        raise PermissionDenied

    expense = get_object_or_404(Expense, pk=pk)
    if expense.trip.traveler_id == request.user.id:
        raise PermissionDenied  # όχι έγκριση στο δικό σου ταξίδι
    before = snapshot(expense, EXPENSE_STATUS_FIELDS)
    expense.status = 'APPROVED'
    expense.is_approved = True
    expense.save()
    log_action(request.user, 'Έγκριση εξόδου', expense,
               diff(before, snapshot(expense, EXPENSE_STATUS_FIELDS)))
    return redirect('trips:trip_detail', pk=expense.trip.pk)


@login_required
@require_POST
def expense_reject(request, pk):
    if not _is_manager(request.user):
        raise PermissionDenied

    expense = get_object_or_404(Expense, pk=pk)
    if expense.trip.traveler_id == request.user.id:
        raise PermissionDenied  # όχι απόρριψη στο δικό σου ταξίδι
    before = snapshot(expense, EXPENSE_STATUS_FIELDS)
    expense.status = 'REJECTED'
    expense.is_approved = False
    expense.save()
    log_action(request.user, 'Απόρριψη εξόδου', expense,
               diff(before, snapshot(expense, EXPENSE_STATUS_FIELDS)))
    return redirect('trips:trip_detail', pk=expense.trip.pk)


@login_required
def add_trip(request):
    is_manager = _is_manager(request.user)
    if request.method == 'POST':
        form = TripForm(request.POST, can_choose_traveler=is_manager)
        if form.is_valid():
            trip = form.save(commit=False)
            if not is_manager or not trip.traveler_id:
                trip.traveler = request.user
            trip.save()
            log_action(request.user, 'Δημιουργία ταξιδιού', trip,
                       diff({}, snapshot(trip, TRIP_FIELDS)))
            return redirect('trips:trip_detail', pk=trip.pk)
    else:
        form = TripForm(can_choose_traveler=is_manager)

    return render(request, 'trips/add_trip.html', {'form': form})

@login_required
def project_list(request):
    if not _is_manager(request.user):
        raise PermissionDenied
    projects = Project.objects.order_by('-is_active', 'code')
    return render(request, 'trips/project_list.html', {'projects': projects})


@login_required
def project_edit(request, pk=None):
    if not _is_manager(request.user):
        raise PermissionDenied
    project = get_object_or_404(Project, pk=pk) if pk else None
    before = snapshot(project, PROJECT_FIELDS) if project else {}
    if request.method == 'POST':
        form = ProjectForm(request.POST, instance=project)
        if form.is_valid():
            project = form.save()
            changes = diff(before, snapshot(project, PROJECT_FIELDS))
            if not before:
                action = 'Δημιουργία έργου'
            elif 'is_active' in changes:
                action = 'Ενεργοποίηση έργου' if project.is_active else 'Απενεργοποίηση έργου'
            else:
                action = 'Αλλαγή έργου'
            if changes:
                log_action(request.user, action, project, changes)
            return redirect('trips:project_list')
    else:
        form = ProjectForm(instance=project)
    return render(request, 'trips/project_form.html', {'form': form, 'project': project})


@login_required
@require_POST
def project_toggle(request, pk):
    if not _is_manager(request.user):
        raise PermissionDenied
    project = get_object_or_404(Project, pk=pk)
    before = snapshot(project, ['is_active'])
    project.is_active = not project.is_active
    project.save(update_fields=['is_active'])
    log_action(request.user,
               'Ενεργοποίηση έργου' if project.is_active else 'Απενεργοποίηση έργου',
               project, diff(before, snapshot(project, ['is_active'])))
    return redirect('trips:project_list')


@login_required
def category_list(request):
    if not _is_manager(request.user):
        raise PermissionDenied
    categories = Category.objects.order_by('-is_active', 'name')
    return render(request, 'trips/category_list.html', {'categories': categories})


@login_required
def category_edit(request, pk=None):
    if not _is_manager(request.user):
        raise PermissionDenied
    category = get_object_or_404(Category, pk=pk) if pk else None
    before = snapshot(category, CATEGORY_FIELDS) if category else {}
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            category = form.save()
            changes = diff(before, snapshot(category, CATEGORY_FIELDS))
            if not before:
                action = 'Δημιουργία κατηγορίας'
            elif 'is_active' in changes:
                action = 'Ενεργοποίηση κατηγορίας' if category.is_active else 'Απενεργοποίηση κατηγορίας'
            else:
                action = 'Αλλαγή κατηγορίας'
            if changes:
                log_action(request.user, action, category, changes)
            return redirect('trips:category_list')
    else:
        form = CategoryForm(instance=category)
    return render(request, 'trips/category_form.html', {'form': form, 'category': category})


@login_required
@require_POST
def category_toggle(request, pk):
    if not _is_manager(request.user):
        raise PermissionDenied
    category = get_object_or_404(Category, pk=pk)
    before = snapshot(category, ['is_active'])
    category.is_active = not category.is_active
    category.save(update_fields=['is_active'])
    log_action(request.user,
               'Ενεργοποίηση κατηγορίας' if category.is_active else 'Απενεργοποίηση κατηγορίας',
               category, diff(before, snapshot(category, ['is_active'])))
    return redirect('trips:category_list')


@login_required
def user_list(request):
    if not _is_manager(request.user):
        raise PermissionDenied
    users = User.objects.order_by('-is_active', 'username')
    return render(request, 'trips/user_list.html', {'users': users})


@login_required
@require_POST
def user_toggle(request, pk):
    if not _is_manager(request.user):
        raise PermissionDenied
    target = get_object_or_404(User, pk=pk)
    if target.pk == request.user.pk:
        raise PermissionDenied  # δεν απενεργοποιείς τον εαυτό σου
    if target.is_superuser and not request.user.is_superuser:
        raise PermissionDenied
    before = snapshot(target, ['is_active'])
    target.is_active = not target.is_active
    target.save(update_fields=['is_active'])
    log_action(request.user,
               'Ενεργοποίηση χρήστη' if target.is_active else 'Απενεργοποίηση χρήστη',
               target, diff(before, snapshot(target, ['is_active'])))
    return redirect('trips:user_list')


@login_required
def company_edit(request):
    if not _is_manager(request.user):
        raise PermissionDenied
    company = CompanySettings.get_solo()
    before = snapshot(company, COMPANY_FIELDS)  # πριν δημιουργηθεί η φόρμα
    if request.method == 'POST':
        form = CompanyForm(request.POST, instance=company)
        if form.is_valid():
            form.save()
            changes = diff(before, snapshot(company, COMPANY_FIELDS))
            if changes:
                log_action(request.user, 'Αλλαγή στοιχείων εταιρείας', company, changes)
            messages.success(request, 'Τα στοιχεία της εταιρείας αποθηκεύτηκαν.')
            return redirect('trips:company_edit')
    else:
        form = CompanyForm(instance=company)
    return render(request, 'trips/company_form.html', {'form': form})