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

    context = {
        'trip': trip,
        'totals': totals,
        'balance': balance,
        'is_manager': _is_manager(request.user),
    }
    return render(request, 'trips/trip_detail.html', context)


@login_required
def add_expense(request, trip_pk):
    """Προσθήκη νέου εξόδου σε συγκεκριμένο ταξίδι"""
    trip = _get_accessible_trip(request.user, trip_pk)

    if request.method == 'POST':
        form = ExpenseForm(request.POST, instance=Expense(trip=trip))
        if form.is_valid():
            form.save()
            return redirect('trips:trip_detail', pk=trip.pk)
    else:
        form = ExpenseForm(instance=Expense(trip=trip))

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
            return redirect('trips:trip_detail', pk=trip.pk)
    else:
        form = AdvancePaymentForm()

    return render(request, 'trips/add_advance.html', {'form': form, 'trip': trip})


# --- Views για Έξοδα ---

@login_required
def expense_edit(request, pk):
    expense = get_object_or_404(Expense, pk=pk)
    if not _is_manager(request.user) and expense.trip.traveler != request.user:
        raise Http404()

    trip_pk = expense.trip.pk
    if request.method == 'POST':
        form = ExpenseForm(request.POST, instance=expense)
        if form.is_valid():
            form.save()
            return redirect('trips:trip_detail', pk=trip_pk)
    else:
        form = ExpenseForm(instance=expense)

    return render(request, 'trips/add_expense.html', {'form': form, 'trip': expense.trip})


@login_required
def expense_delete(request, pk):
    expense = get_object_or_404(Expense, pk=pk)
    if not _is_manager(request.user) and expense.trip.traveler != request.user:
        raise Http404()

    trip_pk = expense.trip.pk
    if request.method == 'POST':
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
    if request.method == 'POST':
        form = AdvancePaymentForm(request.POST, instance=advance)
        if form.is_valid():
            form.save()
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
        advance.delete()
        return redirect('trips:trip_detail', pk=trip_pk)
    return render(request, 'trips/advance_confirm_delete.html', {'advance': advance})


@login_required
@require_POST
def expense_approve(request, pk):
    if not _is_manager(request.user):
        raise PermissionDenied

    expense = get_object_or_404(Expense, pk=pk)
    expense.status = 'APPROVED'
    expense.is_approved = True
    expense.save()
    return redirect('trips:trip_detail', pk=expense.trip.pk)


@login_required
@require_POST
def expense_reject(request, pk):
    if not _is_manager(request.user):
        raise PermissionDenied

    expense = get_object_or_404(Expense, pk=pk)
    expense.status = 'REJECTED'
    expense.is_approved = False
    expense.save()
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
    if request.method == 'POST':
        form = ProjectForm(request.POST, instance=project)
        if form.is_valid():
            form.save()
            return redirect('trips:project_list')
    else:
        form = ProjectForm(instance=project)
    return render(request, 'trips/project_form.html', {'form': form, 'project': project})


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
    if request.method == 'POST':
        form = ProjectForm(request.POST, instance=project)
        if form.is_valid():
            form.save()
            return redirect('trips:project_list')
    else:
        form = ProjectForm(instance=project)
    return render(request, 'trips/project_form.html', {'form': form, 'project': project})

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
    if request.method == 'POST':
        form = ProjectForm(request.POST, instance=project)
        if form.is_valid():
            form.save()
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
    project.is_active = not project.is_active
    project.save(update_fields=['is_active'])
    return redirect('trips:project_list')

@login_required
def project_edit(request, pk=None):
    if not _is_manager(request.user):
        raise PermissionDenied
    project = get_object_or_404(Project, pk=pk) if pk else None
    if request.method == 'POST':
        form = ProjectForm(request.POST, instance=project)
        if form.is_valid():
            form.save()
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
    project.is_active = not project.is_active
    project.save(update_fields=['is_active'])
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
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            form.save()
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
    category.is_active = not category.is_active
    category.save(update_fields=['is_active'])
    return redirect('trips:category_list')

@login_required
def category_edit(request, pk=None):
    if not _is_manager(request.user):
        raise PermissionDenied
    category = get_object_or_404(Category, pk=pk) if pk else None
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            form.save()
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
    category.is_active = not category.is_active
    category.save(update_fields=['is_active'])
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
    target.is_active = not target.is_active
    target.save(update_fields=['is_active'])
    return redirect('trips:user_list')

@login_required
def company_edit(request):
    if not _is_manager(request.user):
        raise PermissionDenied
    company = CompanySettings.get_solo()
    if request.method == 'POST':
        form = CompanyForm(request.POST, instance=company)
        if form.is_valid():
            form.save()
            messages.success(request, 'Τα στοιχεία της εταιρείας αποθηκεύτηκαν.')
            return redirect('trips:company_edit')
    else:
        form = CompanyForm(instance=company)
    return render(request, 'trips/company_form.html', {'form': form})