from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.conf import settings
from django.core.management import call_command

import re
import json 
from trips.audit import log_action

from trips.calculators import calculate_trip_totals
from trips.models import AdvancePayment,AuditLog, Category,CompanySettings, Expense, Project,Settlement, Trip

User = get_user_model()


class BaseTripTestCase(TestCase):
    """Κοινά δεδομένα: ένας manager, δύο ταξιδιώτες και ένα ταξίδι του πρώτου ταξιδιώτη."""

    def setUp(self):
        self.manager = User.objects.create_user(
            username='manager1', password='test-pass-123', role='manager'
        )
        self.traveler = User.objects.create_user(
            username='traveler1', password='test-pass-123', role='traveler'
        )
        self.other_traveler = User.objects.create_user(
            username='traveler2', password='test-pass-123', role='traveler'
        )
        self.project = Project.objects.create(code='PRJ01', name='Ερευνητικό Έργο Α')
        self.category = Category.objects.create(name='Διαμονή')
        self.trip = Trip.objects.create(
            code='TRIP01',
            title='Ερευνητικό Ταξίδι',
            project=self.project,
            traveler=self.traveler,
            start_date=date(2026, 11, 18),
            end_date=date(2026, 11, 22),
        )

    def make_expense(self, status='PENDING', traveler_paid='100.00'):
        return Expense.objects.create(
            trip=self.trip,
            category=self.category,
            date=date(2026, 11, 19),
            amount_in_currency=Decimal(traveler_paid),
            corporate_paid=Decimal('0.00'),
            traveler_paid=Decimal(traveler_paid),
            status=status,
        )


class TripCalculatorTestCase(BaseTripTestCase):
    def test_trip_financial_calculations(self):
        # 610,77 corporate + 105,55 traveler = 716,32 συνολικό
        expense = Expense.objects.create(
            trip=self.trip,
            category=self.category,
            date=date(2026, 11, 19),
            amount_in_currency=Decimal('716.32'),
            corporate_paid=Decimal('610.77'),
            traveler_paid=Decimal('105.55'),
            status='PENDING',
        )

        totals = calculate_trip_totals(self.trip)
        self.assertEqual(totals['total_declared'], Decimal('716.32'))
        self.assertEqual(totals['total_approved'], Decimal('0.00'))

        expense.status = 'APPROVED'
        expense.save()
        totals = calculate_trip_totals(self.trip)
        self.assertEqual(totals['total_approved'], Decimal('716.32'))

        AdvancePayment.objects.create(
            trip=self.trip,
            date=date(2026, 11, 17),
            amount=Decimal('50.00'),
            reference='Προκαταβολή ταξιδιού',
        )
        totals = calculate_trip_totals(self.trip)
        self.assertEqual(totals['total_advances'], Decimal('50.00'))


class TripAccessTestCase(BaseTripTestCase):
    def test_anonymous_user_is_redirected_to_login(self):
        url = reverse('trips:trip_detail', args=[self.trip.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])

    def test_traveler_cannot_access_other_traveler_trip(self):
        self.client.login(username='traveler2', password='test-pass-123')
        url = reverse('trips:trip_detail', args=[self.trip.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_traveler_can_access_own_trip(self):
        self.client.login(username='traveler1', password='test-pass-123')
        url = reverse('trips:trip_detail', args=[self.trip.pk])
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_manager_can_access_any_trip(self):
        self.client.login(username='manager1', password='test-pass-123')
        url = reverse('trips:trip_detail', args=[self.trip.pk])
        self.assertEqual(self.client.get(url).status_code, 200)


class ExpenseApprovalTestCase(BaseTripTestCase):
    def test_traveler_cannot_approve_expense(self):
        expense = self.make_expense()
        self.client.login(username='traveler1', password='test-pass-123')
        response = self.client.post(reverse('trips:expense_approve', args=[expense.pk]))
        self.assertEqual(response.status_code, 403)
        expense.refresh_from_db()
        self.assertEqual(expense.status, 'PENDING')
        self.assertFalse(expense.is_approved)

    def test_traveler_cannot_reject_expense(self):
        expense = self.make_expense()
        self.client.login(username='traveler1', password='test-pass-123')
        response = self.client.post(reverse('trips:expense_reject', args=[expense.pk]))
        self.assertEqual(response.status_code, 403)
        expense.refresh_from_db()
        self.assertEqual(expense.status, 'PENDING')

    def test_manager_can_approve_expense(self):
        expense = self.make_expense()
        self.client.login(username='manager1', password='test-pass-123')
        response = self.client.post(reverse('trips:expense_approve', args=[expense.pk]))
        self.assertRedirects(
            response, reverse('trips:trip_detail', args=[self.trip.pk])
        )
        expense.refresh_from_db()
        self.assertEqual(expense.status, 'APPROVED')
        self.assertTrue(expense.is_approved)

    def test_manager_can_reject_expense(self):
        expense = self.make_expense(status='APPROVED')
        self.client.login(username='manager1', password='test-pass-123')
        self.client.post(reverse('trips:expense_reject', args=[expense.pk]))
        expense.refresh_from_db()
        self.assertEqual(expense.status, 'REJECTED')
        self.assertFalse(expense.is_approved)

    def test_approve_requires_post(self):
        expense = self.make_expense()
        self.client.login(username='manager1', password='test-pass-123')
        response = self.client.get(reverse('trips:expense_approve', args=[expense.pk]))
        self.assertEqual(response.status_code, 405)

    def test_approve_buttons_visible_only_to_manager(self):
        expense = self.make_expense()
        approve_url = reverse('trips:expense_approve', args=[expense.pk])
        detail_url = reverse('trips:trip_detail', args=[self.trip.pk])

        self.client.login(username='traveler1', password='test-pass-123')
        self.assertNotContains(self.client.get(detail_url), approve_url)
        self.client.logout()

        self.client.login(username='manager1', password='test-pass-123')
        self.assertContains(self.client.get(detail_url), approve_url)


class AddExpenseTestCase(BaseTripTestCase):
    def expense_payload(self, expense_date):
        return {
            'category': self.category.pk,
            'date': expense_date,
            'amount_in_currency': '50',
            'currency': 'EUR',
            'exchange_rate': '1.000000',
            'corporate_paid': '0.00',
            'traveler_paid': '50',
            'description': 'Δοκιμαστικό έξοδο',
        }

    def test_valid_expense_is_saved_on_the_trip(self):
        self.client.login(username='traveler1', password='test-pass-123')
        url = reverse('trips:add_expense', args=[self.trip.pk])
        response = self.client.post(url, self.expense_payload('2026-11-19'))
        self.assertRedirects(
            response, reverse('trips:trip_detail', args=[self.trip.pk])
        )
        self.assertEqual(self.trip.expenses.count(), 1)

    def test_expense_outside_trip_dates_is_rejected(self):
        self.client.login(username='traveler1', password='test-pass-123')
        url = reverse('trips:add_expense', args=[self.trip.pk])
        response = self.client.post(url, self.expense_payload('2023-01-01'))
        self.assertEqual(response.status_code, 200)  # η φόρμα ξαναεμφανίζεται με σφάλμα
        self.assertEqual(self.trip.expenses.count(), 0)

    def test_traveler_cannot_add_expense_to_other_travelers_trip(self):
        self.client.login(username='traveler2', password='test-pass-123')
        url = reverse('trips:add_expense', args=[self.trip.pk])
        response = self.client.post(url, self.expense_payload('2026-11-19'))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.trip.expenses.count(), 0)


class AddTripTestCase(BaseTripTestCase):
    def trip_payload(self, traveler=None, **overrides):
        data = {
            'title': 'Νέο Ταξίδι',
            'project': self.project.pk,
            'start_date': '2026-12-01',
            'end_date': '2026-12-05',
        }
        if traveler is not None:
            data['traveler'] = traveler.pk
        data.update(overrides)
        return data

    def test_traveler_form_has_no_traveler_field(self):
        self.client.login(username='traveler1', password='test-pass-123')
        response = self.client.get(reverse('trips:add_trip'))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('traveler', response.context['form'].fields)

    def test_traveler_cannot_create_trip_for_someone_else(self):
        self.client.login(username='traveler1', password='test-pass-123')
        self.client.post(
            reverse('trips:add_trip'), self.trip_payload(traveler=self.other_traveler)
        )
        trip = Trip.objects.get(title='Νέο Ταξίδι')
        self.assertEqual(trip.traveler, self.traveler)

    def test_manager_can_choose_the_traveler(self):
        self.client.login(username='manager1', password='test-pass-123')
        response = self.client.get(reverse('trips:add_trip'))
        self.assertIn('traveler', response.context['form'].fields)
        self.client.post(
            reverse('trips:add_trip'), self.trip_payload(traveler=self.other_traveler)
        )
        trip = Trip.objects.get(title='Νέο Ταξίδι')
        self.assertEqual(trip.traveler, self.other_traveler)

    def test_end_date_before_start_date_is_rejected(self):
        self.client.login(username='manager1', password='test-pass-123')
        response = self.client.post(
            reverse('trips:add_trip'),
            self.trip_payload(
                traveler=self.traveler, start_date='2026-12-10', end_date='2026-12-01'
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Trip.objects.filter(title='Νέο Ταξίδι').exists())


class LogoutTestCase(BaseTripTestCase):
    def test_logout_requires_post_and_redirects_to_login(self):
        self.client.login(username='traveler1', password='test-pass-123')
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        response = self.client.post(reverse('logout'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])
        # μετά το logout η λίστα ταξιδιών ξαναζητά σύνδεση
        self.assertEqual(self.client.get(reverse('trips:trip_list')).status_code, 302)

    def test_logout_form_is_shown_on_main_pages(self):
        self.client.login(username='traveler1', password='test-pass-123')
        logout_action = 'action="%s"' % reverse('logout')
        list_page = self.client.get(reverse('trips:trip_list'))
        detail_page = self.client.get(reverse('trips:trip_detail', args=[self.trip.pk]))
        self.assertContains(list_page, logout_action)
        self.assertContains(detail_page, logout_action)

class ExpenseFormDatesTestCase(BaseTripTestCase):
    """Βήματα 4-5: min/max, αρχική ημερομηνία και μορφή d/m/Y στη φόρμα εξόδου."""

    def test_new_expense_form_is_prefilled_with_trip_start(self):
        self.client.login(username='traveler1', password='test-pass-123')
        response = self.client.get(reverse('trips:add_expense', args=[self.trip.pk]))
        self.assertContains(response, 'value="2026-11-18"')
        self.assertContains(response, 'min="2026-11-18"')
        self.assertContains(response, 'max="2026-11-22"')
        self.assertContains(response, '18/11/2026')

    def test_edit_expense_form_keeps_its_own_date(self):
        expense = self.make_expense()  # ημερομηνία 2026-11-19
        self.client.login(username='traveler1', password='test-pass-123')
        response = self.client.get(reverse('trips:expense_edit', args=[expense.pk]))
        self.assertContains(response, 'value="2026-11-19"')

    def test_out_of_range_error_message_uses_dmy_format(self):
        self.client.login(username='traveler1', password='test-pass-123')
        response = self.client.post(
            reverse('trips:add_expense', args=[self.trip.pk]),
            {
                'category': self.category.pk,
                'date': '2023-01-01',
                'amount_in_currency': '50',
                'currency': 'EUR',
                'exchange_rate': '1.000000',
                'corporate_paid': '0.00',
                'traveler_paid': '50',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '01/01/2023')

class TripListPageTestCase(BaseTripTestCase):
    def test_new_trip_button_appears_once_with_many_trips(self):
        Trip.objects.create(
            code='TRIP02', title='Δεύτερο', project=self.project,
            traveler=self.traveler,
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 3),
        )
        self.client.login(username='traveler1', password='test-pass-123')
        response = self.client.get(reverse('trips:trip_list'))
        self.assertContains(
            response, 'href="%s"' % reverse('trips:add_trip'), count=1
        )

    def test_new_trip_button_visible_when_user_has_no_trips(self):
        self.client.login(username='traveler2', password='test-pass-123')
        response = self.client.get(reverse('trips:trip_list'))
        self.assertContains(response, 'href="%s"' % reverse('trips:add_trip'))

class ExpensePaymentSplitTestCase(BaseTripTestCase):
    def payload(self, amount, corporate, traveler, currency='EUR', rate='1.000000'):
        return {
            'category': self.category.pk,
            'date': '2026-11-19',
            'amount_in_currency': amount,
            'currency': currency,
            'exchange_rate': rate,
            'corporate_paid': corporate,
            'traveler_paid': traveler,
            'description': 'Δοκιμή',
        }

    def post(self, data):
        self.client.login(username='manager1', password='test-pass-123')
        return self.client.post(
            reverse('trips:add_expense', args=[self.trip.pk]), data
        )

    def test_mismatched_split_is_rejected(self):
        response = self.post(self.payload('170', '100', '15'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '115.00')
        self.assertContains(response, '170.00')
        self.assertEqual(self.trip.expenses.count(), 0)
    
    def test_one_cent_difference_is_rejected(self):
        response = self.post(self.payload('170', '100', '69.99'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.trip.expenses.count(), 0)    

    def test_matching_split_is_saved(self):
        self.post(self.payload('170', '100', '70'))
        self.assertEqual(self.trip.expenses.count(), 1)

    def test_foreign_currency_split_uses_converted_amount(self):
        # 110 USD με ισοτιμία 1,1 = 100 EUR
        self.post(self.payload('110', '60', '40', currency='USD', rate='1.100000'))
        self.assertEqual(self.trip.expenses.count(), 1)

class TripCodeTestCase(BaseTripTestCase):
    def create_trip(self, start):
        return Trip.objects.create(
            title='Αυτόματο', project=self.project, traveler=self.traveler,
            start_date=start, end_date=start,
        )

    def test_code_is_generated_automatically(self):
        self.assertEqual(self.create_trip(date(2026, 12, 1)).code, 'TRV-2026-0001')

    def test_codes_increment_and_are_unique(self):
        first = self.create_trip(date(2026, 12, 1))
        second = self.create_trip(date(2026, 12, 2))
        self.assertEqual(first.code, 'TRV-2026-0001')
        self.assertEqual(second.code, 'TRV-2026-0002')

    def test_year_follows_start_date(self):
        self.assertEqual(self.create_trip(date(2027, 1, 5)).code, 'TRV-2027-0001')

    def test_existing_code_is_kept_on_save(self):
        self.trip.title = 'Άλλος τίτλος'
        self.trip.save()
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.code, 'TRIP01')

    def test_form_has_no_code_field_and_new_trip_gets_code(self):
        self.client.login(username='traveler1', password='test-pass-123')
        response = self.client.get(reverse('trips:add_trip'))
        self.assertNotIn('code', response.context['form'].fields)
        self.client.post(reverse('trips:add_trip'), {
            'title': 'Από φόρμα', 'project': self.project.pk,
            'start_date': '2026-12-01', 'end_date': '2026-12-05',
        })
        self.assertEqual(Trip.objects.get(title='Από φόρμα').code, 'TRV-2026-0001')

    def test_inactive_projects_are_not_offered(self):
        inactive = Project.objects.create(code='OLD', name='Παλιό', is_active=False)
        self.client.login(username='traveler1', password='test-pass-123')
        response = self.client.get(reverse('trips:add_trip'))
        self.assertNotIn(inactive, response.context['form'].fields['project'].queryset)

class LoginPageTestCase(TestCase):
    def test_login_page_uses_base_layout_with_bootstrap(self):
        response = self.client.get(reverse('login'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'trips/base.html')
        self.assertContains(response, 'bootstrap')
        self.assertContains(response, 'name="viewport"')

class ProjectManagementTestCase(BaseTripTestCase):
    def test_traveler_cannot_open_project_pages(self):
        self.client.login(username='traveler1', password='test-pass-123')
        self.assertEqual(self.client.get(reverse('trips:project_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('trips:project_add')).status_code, 403)
        response = self.client.post(reverse('trips:project_toggle', args=[self.project.pk]))
        self.assertEqual(response.status_code, 403)
        self.project.refresh_from_db()
        self.assertTrue(self.project.is_active)

    def test_manager_can_create_project_with_grant_agreement(self):
        self.client.login(username='manager1', password='test-pass-123')
        self.client.post(reverse('trips:project_add'), {
            'code': 'ALFIE', 'name': 'Πλήρες όνομα Alfie',
            'grant_agreement': '123456', 'is_active': 'on',
        })
        project = Project.objects.get(code='ALFIE')
        self.assertEqual(project.grant_agreement, '123456')
        self.assertTrue(project.is_active)

    def test_duplicate_code_is_rejected(self):
        self.client.login(username='manager1', password='test-pass-123')
        response = self.client.post(reverse('trips:project_add'), {
            'code': 'PRJ01', 'name': 'Διπλότυπο', 'is_active': 'on',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Project.objects.filter(code='PRJ01').count(), 1)

    def test_toggle_deactivates_and_keeps_project(self):
        self.client.login(username='manager1', password='test-pass-123')
        self.client.post(reverse('trips:project_toggle', args=[self.project.pk]))
        self.project.refresh_from_db()
        self.assertFalse(self.project.is_active)
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())

    def test_inactive_project_hidden_for_new_trips_but_shown_on_old_trip(self):
        self.project.is_active = False
        self.project.save()
        self.client.login(username='manager1', password='test-pass-123')
        form = self.client.get(reverse('trips:add_trip')).context['form']
        self.assertNotIn(self.project, form.fields['project'].queryset)
        detail = self.client.get(reverse('trips:trip_detail', args=[self.trip.pk]))
        self.assertContains(detail, self.project.name)

    def test_projects_menu_link_only_for_managers(self):
        link = reverse('trips:project_list')
        self.client.login(username='traveler1', password='test-pass-123')
        self.assertNotContains(self.client.get(reverse('trips:trip_list')), 'href="%s"' % link)
        self.client.logout()
        self.client.login(username='manager1', password='test-pass-123')
        self.assertContains(self.client.get(reverse('trips:trip_list')), 'href="%s"' % link)

class CategoryManagementTestCase(BaseTripTestCase):
    def test_default_categories_are_seeded(self):
        for name in ['Αεροπορικά', 'Ξενοδοχείο', 'Taxi', 'Parking', 'Λοιπά']:
            self.assertTrue(Category.objects.filter(name=name, is_active=True).exists())

    def test_traveler_cannot_open_category_pages(self):
        self.client.login(username='traveler1', password='test-pass-123')
        self.assertEqual(self.client.get(reverse('trips:category_list')).status_code, 403)
        response = self.client.post(reverse('trips:category_toggle', args=[self.category.pk]))
        self.assertEqual(response.status_code, 403)
        self.category.refresh_from_db()
        self.assertTrue(self.category.is_active)

    def test_manager_can_create_category(self):
        self.client.login(username='manager1', password='test-pass-123')
        self.client.post(reverse('trips:category_add'), {'name': 'Ασφάλιση', 'is_active': 'on'})
        self.assertTrue(Category.objects.filter(name='Ασφάλιση', is_active=True).exists())

    def test_toggle_deactivates_and_keeps_category(self):
        self.client.login(username='manager1', password='test-pass-123')
        self.client.post(reverse('trips:category_toggle', args=[self.category.pk]))
        self.category.refresh_from_db()
        self.assertFalse(self.category.is_active)

    def test_inactive_category_hidden_in_new_expense_form(self):
        self.category.is_active = False
        self.category.save()
        self.client.login(username='traveler1', password='test-pass-123')
        form = self.client.get(reverse('trips:add_expense', args=[self.trip.pk])).context['form']
        self.assertNotIn(self.category, form.fields['category'].queryset)

    def test_old_expense_keeps_its_inactive_category_on_edit(self):
        expense = self.make_expense()
        self.category.is_active = False
        self.category.save()
        self.client.login(username='traveler1', password='test-pass-123')
        form = self.client.get(reverse('trips:expense_edit', args=[expense.pk])).context['form']
        self.assertIn(self.category, form.fields['category'].queryset)

    def test_categories_menu_link_only_for_managers(self):
        link = 'href="%s"' % reverse('trips:category_list')
        self.client.login(username='traveler1', password='test-pass-123')
        self.assertNotContains(self.client.get(reverse('trips:trip_list')), link)
        self.client.logout()
        self.client.login(username='manager1', password='test-pass-123')
        self.assertContains(self.client.get(reverse('trips:trip_list')), link)

class UserManagementTestCase(BaseTripTestCase):
    def toggle(self, user):
        return self.client.post(reverse('trips:user_toggle', args=[user.pk]))

    def test_traveler_cannot_open_or_toggle_users(self):
        self.client.login(username='traveler1', password='test-pass-123')
        self.assertEqual(self.client.get(reverse('trips:user_list')).status_code, 403)
        self.assertEqual(self.toggle(self.other_traveler).status_code, 403)
        self.other_traveler.refresh_from_db()
        self.assertTrue(self.other_traveler.is_active)

    def test_manager_deactivates_and_reactivates_user_without_deleting(self):
        self.client.login(username='manager1', password='test-pass-123')
        self.toggle(self.other_traveler)
        self.other_traveler.refresh_from_db()
        self.assertFalse(self.other_traveler.is_active)
        self.assertTrue(User.objects.filter(pk=self.other_traveler.pk).exists())
        self.toggle(self.other_traveler)
        self.other_traveler.refresh_from_db()
        self.assertTrue(self.other_traveler.is_active)

    def test_inactive_user_cannot_login(self):
        self.traveler.is_active = False
        self.traveler.save()
        self.assertFalse(
            self.client.login(username='traveler1', password='test-pass-123')
        )

    def test_logged_in_user_loses_access_when_deactivated(self):
        from django.test import Client
        manager_client = Client()
        manager_client.login(username='manager1', password='test-pass-123')
        self.client.login(username='traveler1', password='test-pass-123')
        self.assertEqual(self.client.get(reverse('trips:trip_list')).status_code, 200)
        manager_client.post(reverse('trips:user_toggle', args=[self.traveler.pk]))
        self.assertEqual(self.client.get(reverse('trips:trip_list')).status_code, 302)

    def test_trips_of_inactive_user_remain(self):
        self.client.login(username='manager1', password='test-pass-123')
        self.toggle(self.traveler)
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.traveler, self.traveler)
        detail = self.client.get(reverse('trips:trip_detail', args=[self.trip.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, 'traveler1')

    def test_inactive_user_not_offered_for_new_trips(self):
        self.other_traveler.is_active = False
        self.other_traveler.save()
        self.client.login(username='manager1', password='test-pass-123')
        form = self.client.get(reverse('trips:add_trip')).context['form']
        queryset = form.fields['traveler'].queryset
        self.assertNotIn(self.other_traveler, queryset)
        self.assertIn(self.traveler, queryset)

    def test_manager_cannot_deactivate_self(self):
        self.client.login(username='manager1', password='test-pass-123')
        self.assertEqual(self.toggle(self.manager).status_code, 403)
        self.manager.refresh_from_db()
        self.assertTrue(self.manager.is_active)

    def test_non_superuser_manager_cannot_touch_superuser(self):
        boss = User.objects.create_superuser('boss', password='test-pass-123')
        self.client.login(username='manager1', password='test-pass-123')
        self.assertEqual(self.toggle(boss).status_code, 403)
        boss.refresh_from_db()
        self.assertTrue(boss.is_active)

    def test_users_menu_link_only_for_managers(self):
        link = 'href="%s"' % reverse('trips:user_list')
        self.client.login(username='traveler1', password='test-pass-123')
        self.assertNotContains(self.client.get(reverse('trips:trip_list')), link)
        self.client.logout()
        self.client.login(username='manager1', password='test-pass-123')
        self.assertContains(self.client.get(reverse('trips:trip_list')), link)

class CompanySettingsTestCase(BaseTripTestCase):
    def test_default_record_is_catalink(self):
        company = CompanySettings.get_solo()
        self.assertEqual(company.name, 'Catalink Ltd')
        self.assertEqual(company.vat_number, '')
        CompanySettings.get_solo()
        self.assertEqual(CompanySettings.objects.count(), 1)

    def test_only_one_record_can_exist(self):
        CompanySettings.objects.create(name='Πρώτη')
        CompanySettings.objects.create(name='Δεύτερη')
        self.assertEqual(CompanySettings.objects.count(), 1)
        self.assertEqual(CompanySettings.objects.get().name, 'Δεύτερη')

    def test_traveler_cannot_open_or_edit_company(self):
        self.client.login(username='traveler1', password='test-pass-123')
        url = reverse('trips:company_edit')
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.post(url, {'name': 'Χακαρισμένο', 'vat_number': '1'}).status_code, 403
        )
        self.assertEqual(CompanySettings.get_solo().name, 'Catalink Ltd')

    def test_manager_can_edit_company(self):
        self.client.login(username='manager1', password='test-pass-123')
        response = self.client.post(
            reverse('trips:company_edit'),
            {'name': 'Catalink Ltd', 'vat_number': ' 123456789 '},
            follow=True,
        )
        self.assertContains(response, 'αποθηκεύτηκαν')
        company = CompanySettings.get_solo()
        self.assertEqual(company.vat_number, '123456789')
        self.assertEqual(CompanySettings.objects.count(), 1)

    def test_vat_number_can_stay_empty(self):
        self.client.login(username='manager1', password='test-pass-123')
        response = self.client.post(
            reverse('trips:company_edit'), {'name': 'Catalink Ltd', 'vat_number': ''}
        )
        self.assertEqual(response.status_code, 302)

    def test_admin_cannot_add_second_or_delete(self):
        User.objects.create_superuser('boss', password='test-pass-123')
        self.client.login(username='boss', password='test-pass-123')
        company = CompanySettings.get_solo()
        add = self.client.get(reverse('admin:trips_companysettings_add'))
        self.assertEqual(add.status_code, 403)
        delete = self.client.get(
            reverse('admin:trips_companysettings_delete', args=[company.pk])
        )
        self.assertEqual(delete.status_code, 403)

    def test_company_menu_link_only_for_managers(self):
        link = 'href="%s"' % reverse('trips:company_edit')
        self.client.login(username='traveler1', password='test-pass-123')
        self.assertNotContains(self.client.get(reverse('trips:trip_list')), link)
        self.client.logout()
        self.client.login(username='manager1', password='test-pass-123')
        self.assertContains(self.client.get(reverse('trips:trip_list')), link)   

class AuditLogTestCase(BaseTripTestCase):
    def last_log(self):
        return AuditLog.objects.order_by('-id').first()

    def changes(self, log):
        return json.loads(log.changes)

    def login_manager(self):
        self.client.login(username='manager1', password='test-pass-123')

    def test_log_action_stores_user_time_action_changes_and_comment(self):
        log_action(self.manager, 'Δοκιμή', self.trip,
                   {'title': {'before': 'α', 'after': 'β'}}, 'σχόλιο')
        log = self.last_log()
        self.assertEqual(log.user, self.manager)
        self.assertIsNotNone(log.timestamp)
        self.assertIn('Δοκιμή', log.action)
        self.assertEqual(log.comment, 'σχόλιο')
        self.assertEqual(self.changes(log)['title']['after'], 'β')

    def test_log_without_user_is_allowed(self):
        log_action(None, 'Χωρίς χρήστη')
        self.assertIsNone(self.last_log().user)

    def test_expense_approval_is_logged_with_before_and_after(self):
        expense = self.make_expense()
        self.login_manager()
        self.client.post(reverse('trips:expense_approve', args=[expense.pk]))
        log = self.last_log()
        self.assertEqual(log.user, self.manager)
        self.assertIn('Έγκριση εξόδου', log.action)
        self.assertEqual(self.changes(log)['status'], {'before': 'PENDING', 'after': 'APPROVED'})

    def test_expense_rejection_is_logged(self):
        expense = self.make_expense(status='APPROVED')
        self.login_manager()
        self.client.post(reverse('trips:expense_reject', args=[expense.pk]))
        log = self.last_log()
        self.assertIn('Απόρριψη εξόδου', log.action)
        self.assertEqual(self.changes(log)['status'], {'before': 'APPROVED', 'after': 'REJECTED'})

    def test_denied_actions_leave_no_log(self):
        expense = self.make_expense()
        self.client.login(username='traveler1', password='test-pass-123')
        self.client.post(reverse('trips:expense_approve', args=[expense.pk]))
        self.client.post(reverse('trips:project_toggle', args=[self.project.pk]))
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_advance_create_edit_delete_are_logged(self):
        self.login_manager()
        self.client.post(reverse('trips:add_advance', args=[self.trip.pk]),
                         {'amount': '50.00', 'date': '2026-11-17', 'reference': 'REF1'})
        advance = AdvancePayment.objects.get()
        log = self.last_log()
        self.assertIn('Προσθήκη προκαταβολής', log.action)
        self.assertEqual(log.comment, 'Ταξίδι TRIP01')
        self.assertEqual(self.changes(log)['amount'], {'before': None, 'after': '50'})

        self.client.post(reverse('trips:advance_edit', args=[advance.pk]),
                         {'amount': '60', 'date': '2026-11-17', 'reference': 'REF1'})
        log = self.last_log()
        self.assertIn('Αλλαγή προκαταβολής', log.action)
        self.assertEqual(self.changes(log), {'amount': {'before': '50', 'after': '60'}})

        self.client.post(reverse('trips:advance_delete', args=[advance.pk]))
        log = self.last_log()
        self.assertIn('Διαγραφή προκαταβολής', log.action)
        self.assertEqual(self.changes(log)['amount'], {'before': '60', 'after': None})
        self.assertFalse(AdvancePayment.objects.exists())

    def test_advance_edit_without_real_change_is_not_logged(self):
        self.login_manager()
        advance = AdvancePayment.objects.create(
            trip=self.trip, amount=Decimal('50.00'), date=date(2026, 11, 17), reference='R')
        self.client.post(reverse('trips:advance_edit', args=[advance.pk]),
                         {'amount': '50', 'date': '2026-11-17', 'reference': 'R'})
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_trip_creation_is_logged(self):
        self.client.login(username='traveler1', password='test-pass-123')
        self.client.post(reverse('trips:add_trip'), {
            'title': 'Για ιστορικό', 'project': self.project.pk,
            'start_date': '2026-12-01', 'end_date': '2026-12-05',
        })
        log = self.last_log()
        self.assertEqual(log.user, self.traveler)
        self.assertIn('Δημιουργία ταξιδιού', log.action)
        self.assertEqual(self.changes(log)['code']['after'], 'TRV-2026-0001')

    def test_project_deactivation_via_toggle_and_via_form_is_logged(self):
        self.login_manager()
        self.client.post(reverse('trips:project_toggle', args=[self.project.pk]))
        log = self.last_log()
        self.assertIn('Απενεργοποίηση έργου', log.action)
        self.assertEqual(self.changes(log)['is_active'], {'before': True, 'after': False})

        self.client.post(reverse('trips:project_toggle', args=[self.project.pk]))
        self.assertIn('Ενεργοποίηση έργου', self.last_log().action)

        # από τη φόρμα επεξεργασίας (χωρίς το checkbox "Ενεργό")
        self.client.post(reverse('trips:project_edit', args=[self.project.pk]),
                         {'code': 'PRJ01', 'name': self.project.name})
        log = self.last_log()
        self.assertIn('Απενεργοποίηση έργου', log.action)
        self.assertEqual(self.changes(log)['is_active']['after'], False)

    def test_project_creation_is_logged_and_failed_form_is_not(self):
        self.login_manager()
        self.client.post(reverse('trips:project_add'),
                         {'code': 'PRJ01', 'name': 'Διπλότυπο', 'is_active': 'on'})
        self.assertEqual(AuditLog.objects.count(), 0)
        self.client.post(reverse('trips:project_add'),
                         {'code': 'ALFIE', 'name': 'Alfie', 'grant_agreement': '99', 'is_active': 'on'})
        log = self.last_log()
        self.assertIn('Δημιουργία έργου', log.action)
        self.assertEqual(self.changes(log)['grant_agreement']['after'], '99')

    def test_category_and_user_deactivation_are_logged(self):
        self.login_manager()
        self.client.post(reverse('trips:category_toggle', args=[self.category.pk]))
        self.assertIn('Απενεργοποίηση κατηγορίας', self.last_log().action)
        self.client.post(reverse('trips:user_toggle', args=[self.other_traveler.pk]))
        log = self.last_log()
        self.assertIn('Απενεργοποίηση χρήστη', log.action)
        self.assertEqual(log.user, self.manager)
        self.assertEqual(self.changes(log)['is_active'], {'before': True, 'after': False})  

class PermissionRulesTestCase(BaseTripTestCase):
    def login(self, username):
        self.client.login(username=username, password='test-pass-123')

    def own_trip_expense(self):
        """Έξοδο σε ταξίδι όπου ο ίδιος ο manager είναι ο ταξιδιώτης."""
        trip = Trip.objects.create(
            title='Ταξίδι manager', project=self.project, traveler=self.manager,
            start_date=date(2026, 11, 18), end_date=date(2026, 11, 22),
        )
        return Expense.objects.create(
            trip=trip, category=self.category, date=date(2026, 11, 19),
            amount_in_currency=Decimal('10.00'), traveler_paid=Decimal('10.00'),
        )

    def payload(self, **overrides):
        data = {
            'category': self.category.pk, 'date': '2026-11-19',
            'amount_in_currency': '100', 'currency': 'EUR',
            'exchange_rate': '1.000000', 'description': 'Δοκιμή',
        }
        data.update(overrides)
        return data

    # --- 1. Ο manager δεν εγκρίνει στο δικό του ταξίδι ---
    def test_manager_cannot_approve_or_reject_expense_on_own_trip(self):
        expense = self.own_trip_expense()
        self.login('manager1')
        approve = self.client.post(reverse('trips:expense_approve', args=[expense.pk]))
        reject = self.client.post(reverse('trips:expense_reject', args=[expense.pk]))
        self.assertEqual(approve.status_code, 403)
        self.assertEqual(reject.status_code, 403)
        expense.refresh_from_db()
        self.assertEqual(expense.status, 'PENDING')
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_approve_buttons_hidden_on_own_trip_but_shown_on_others(self):
        own = self.own_trip_expense()
        other = self.make_expense()
        self.login('manager1')
        own_page = self.client.get(reverse('trips:trip_detail', args=[own.trip.pk]))
        self.assertNotContains(own_page, reverse('trips:expense_approve', args=[own.pk]))
        other_page = self.client.get(reverse('trips:trip_detail', args=[self.trip.pk]))
        self.assertContains(other_page, reverse('trips:expense_approve', args=[other.pk]))

    # --- 2. Κλείδωμα εγκεκριμένων/απορριφθέντων για τον ταξιδιώτη ---
    def test_traveler_cannot_edit_or_delete_approved_or_rejected_expense(self):
        self.login('traveler1')
        for status in ('APPROVED', 'REJECTED'):
            expense = self.make_expense(status=status)
            edit = reverse('trips:expense_edit', args=[expense.pk])
            delete = reverse('trips:expense_delete', args=[expense.pk])
            self.assertEqual(self.client.get(edit).status_code, 403)
            self.assertEqual(
                self.client.post(edit, self.payload(amount_in_currency='999')).status_code, 403
            )
            self.assertEqual(self.client.get(delete).status_code, 403)
            self.assertEqual(self.client.post(delete).status_code, 403)
            expense.refresh_from_db()
            self.assertEqual(expense.amount_in_currency, Decimal('100.00'))

    def test_traveler_can_edit_and_delete_pending_expense(self):
        expense = self.make_expense()
        self.login('traveler1')
        response = self.client.post(
            reverse('trips:expense_edit', args=[expense.pk]),
            self.payload(amount_in_currency='80'),
        )
        self.assertEqual(response.status_code, 302)
        expense.refresh_from_db()
        self.assertEqual(expense.amount_in_currency, Decimal('80.00'))
        self.client.post(reverse('trips:expense_delete', args=[expense.pk]))
        self.assertFalse(Expense.objects.filter(pk=expense.pk).exists())

    def test_manager_can_still_open_edit_form_of_approved_expense(self):
        expense = self.make_expense(status='APPROVED')
        self.login('manager1')
        response = self.client.get(reverse('trips:expense_edit', args=[expense.pk]))
        self.assertEqual(response.status_code, 200)

    def test_edit_delete_buttons_hidden_for_traveler_on_locked_expense(self):
        locked = self.make_expense(status='APPROVED')
        pending = self.make_expense()
        self.login('traveler1')
        page = self.client.get(reverse('trips:trip_detail', args=[self.trip.pk]))
        self.assertNotContains(page, reverse('trips:expense_edit', args=[locked.pk]))
        self.assertNotContains(page, reverse('trips:expense_delete', args=[locked.pk]))
        self.assertContains(page, reverse('trips:expense_edit', args=[pending.pk]))
        self.assertContains(page, reverse('trips:expense_delete', args=[pending.pk]))

    # --- 3. «Πληρώθηκε από εταιρεία» μόνο για manager ---
    def test_payment_fields_only_visible_to_manager(self):
        url = reverse('trips:add_expense', args=[self.trip.pk])
        self.login('traveler1')
        fields = self.client.get(url).context['form'].fields
        self.assertNotIn('corporate_paid', fields)
        self.assertNotIn('traveler_paid', fields)
        self.client.logout()
        self.login('manager1')
        fields = self.client.get(url).context['form'].fields
        self.assertIn('corporate_paid', fields)
        self.assertIn('traveler_paid', fields)

    def test_traveler_paid_equals_eur_total_and_tampering_is_ignored(self):
        self.login('traveler1')
        self.client.post(
            reverse('trips:add_expense', args=[self.trip.pk]),
            self.payload(corporate_paid='999', traveler_paid='1'),
        )
        expense = self.trip.expenses.get()
        self.assertEqual(expense.corporate_paid, Decimal('0.00'))
        self.assertEqual(expense.traveler_paid, Decimal('100.00'))

    def test_traveler_paid_uses_converted_amount_for_foreign_currency(self):
        self.login('traveler1')
        self.client.post(
            reverse('trips:add_expense', args=[self.trip.pk]),
            self.payload(amount_in_currency='110', currency='USD', exchange_rate='1.100000'),
        )
        self.assertEqual(self.trip.expenses.get().traveler_paid, Decimal('100.00'))

    def test_traveler_edit_keeps_corporate_amount_set_by_manager(self):
        expense = Expense.objects.create(
            trip=self.trip, category=self.category, date=date(2026, 11, 19),
            amount_in_currency=Decimal('100.00'),
            corporate_paid=Decimal('60.00'), traveler_paid=Decimal('40.00'),
        )
        self.login('traveler1')
        self.client.post(
            reverse('trips:expense_edit', args=[expense.pk]),
            self.payload(amount_in_currency='120'),
        )
        expense.refresh_from_db()
        self.assertEqual(expense.corporate_paid, Decimal('60.00'))
        self.assertEqual(expense.traveler_paid, Decimal('60.00'))

    def test_traveler_cannot_lower_amount_below_corporate_payment(self):
        expense = Expense.objects.create(
            trip=self.trip, category=self.category, date=date(2026, 11, 19),
            amount_in_currency=Decimal('100.00'),
            corporate_paid=Decimal('60.00'), traveler_paid=Decimal('40.00'),
        )
        self.login('traveler1')
        response = self.client.post(
            reverse('trips:expense_edit', args=[expense.pk]),
            self.payload(amount_in_currency='50'),
        )
        self.assertEqual(response.status_code, 200)
        expense.refresh_from_db()
        self.assertEqual(expense.amount_in_currency, Decimal('100.00'))

    def test_manager_sets_corporate_and_traveler_amounts(self):
        self.login('manager1')
        self.client.post(
            reverse('trips:add_expense', args=[self.trip.pk]),
            self.payload(amount_in_currency='170', corporate_paid='100', traveler_paid='70'),
        )
        expense = self.trip.expenses.get()
        self.assertEqual(expense.corporate_paid, Decimal('100.00'))
        self.assertEqual(expense.traveler_paid, Decimal('70.00'))

    # --- 4. Προκαταβολές ---
    def test_advance_controls_hidden_and_blocked_for_traveler(self):
        advance = AdvancePayment.objects.create(
            trip=self.trip, amount=Decimal('50.00'), date=date(2026, 11, 17)
        )
        urls = [
            reverse('trips:add_advance', args=[self.trip.pk]),
            reverse('trips:advance_edit', args=[advance.pk]),
            reverse('trips:advance_delete', args=[advance.pk]),
        ]
        detail = reverse('trips:trip_detail', args=[self.trip.pk])
        self.login('traveler1')
        page = self.client.get(detail)
        for url in urls:
            self.assertNotContains(page, url)
            self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        self.login('manager1')
        page = self.client.get(detail)
        for url in urls:
            self.assertContains(page, url)

    # --- Ιστορικό εξόδων ---
    def test_expense_create_edit_delete_are_logged(self):
        self.login('traveler1')
        self.client.post(
            reverse('trips:add_expense', args=[self.trip.pk]),
            self.payload(amount_in_currency='50'),
        )
        expense = Expense.objects.get()
        log = AuditLog.objects.order_by('-id').first()
        self.assertIn('Δημιουργία εξόδου', log.action)
        self.assertEqual(log.user, self.traveler)
        self.assertEqual(log.comment, 'Ταξίδι TRIP01')
        self.assertEqual(json.loads(log.changes)['amount_in_currency']['after'], '50')

        self.client.post(
            reverse('trips:expense_edit', args=[expense.pk]),
            self.payload(amount_in_currency='60'),
        )
        log = AuditLog.objects.order_by('-id').first()
        self.assertIn('Αλλαγή εξόδου', log.action)
        self.assertEqual(json.loads(log.changes), {
            'amount_in_currency': {'before': '50', 'after': '60'},
            'traveler_paid': {'before': '50', 'after': '60'},
        })

        self.client.post(reverse('trips:expense_delete', args=[expense.pk]))
        log = AuditLog.objects.order_by('-id').first()
        self.assertIn('Διαγραφή εξόδου', log.action)
        self.assertFalse(Expense.objects.exists())  

class AdminLockdownTestCase(BaseTripTestCase):
    def setUp(self):
        super().setUp()
        self.boss = User.objects.create_superuser('boss', password='test-pass-123')
        self.client.login(username='boss', password='test-pass-123')

    def expense_form_data(self, expense, **overrides):
        data = {
            'trip': expense.trip_id, 'category': expense.category_id,
            'date': '2026-11-19', 'description': '', 'rejection_reason': '',
            'is_active': 'on',
        }
        data.update(overrides)
        return data

    # --- Έξοδα: μόνο για ανάγνωση τα κρίσιμα πεδία ---
    def test_expense_status_and_amounts_are_read_only_in_admin(self):
        expense = self.make_expense()
        url = reverse('admin:trips_expense_change', args=[expense.pk])
        form = self.client.get(url).context['adminform'].form
        for name in ('status', 'is_approved', 'amount_in_currency', 'currency',
                     'exchange_rate', 'corporate_paid', 'traveler_paid'):
            self.assertNotIn(name, form.fields)
        response = self.client.post(url, self.expense_form_data(
            expense, description='Νέα', status='APPROVED',
            amount_in_currency='1', traveler_paid='1',
        ))
        self.assertEqual(response.status_code, 302)
        expense.refresh_from_db()
        self.assertEqual(expense.status, 'PENDING')
        self.assertFalse(expense.is_approved)
        self.assertEqual(expense.amount_in_currency, Decimal('100.00'))
        self.assertEqual(expense.description, 'Νέα')

    def test_expense_cannot_be_added_or_deleted_in_admin(self):
        expense = self.make_expense()
        self.assertEqual(self.client.get(reverse('admin:trips_expense_add')).status_code, 403)
        delete = reverse('admin:trips_expense_delete', args=[expense.pk])
        self.assertEqual(self.client.get(delete).status_code, 403)

    def test_trip_status_and_code_are_read_only_in_admin(self):
        url = reverse('admin:trips_trip_change', args=[self.trip.pk])
        form = self.client.get(url).context['adminform'].form
        self.assertNotIn('status', form.fields)
        self.assertNotIn('code', form.fields)

    # --- Χωρίς διαγραφή, με απενεργοποίηση ---
    def test_delete_is_removed_for_users_catalogs_trips_and_advances(self):
        advance = AdvancePayment.objects.create(
            trip=self.trip, amount=Decimal('5.00'), date=date(2026, 11, 17))
        targets = {
            'user': self.traveler, 'project': self.project, 'category': self.category,
            'trip': self.trip, 'advancepayment': advance,
        }
        for model, obj in targets.items():
            url = reverse(f'admin:trips_{model}_delete', args=[obj.pk])
            self.assertEqual(self.client.get(url).status_code, 403, model)

    def test_deactivate_action_replaces_delete_selected_and_is_logged(self):
        url = reverse('admin:trips_project_changelist')
        page = self.client.get(url)
        self.assertContains(page, 'deactivate_selected')
        self.assertNotContains(page, 'delete_selected')

        self.client.post(url, {
            'action': 'deactivate_selected', '_selected_action': [self.project.pk], 'index': 0,
        })
        self.project.refresh_from_db()
        self.assertFalse(self.project.is_active)
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())
        log = AuditLog.objects.order_by('-id').first()
        self.assertEqual(log.user, self.boss)
        self.assertIn('Απενεργοποίηση', log.action)
        self.assertEqual(json.loads(log.changes)['is_active'], {'before': True, 'after': False})

        self.client.post(url, {
            'action': 'activate_selected', '_selected_action': [self.project.pk], 'index': 0,
        })
        self.project.refresh_from_db()
        self.assertTrue(self.project.is_active)

    def test_user_deactivate_action_skips_own_account(self):
        url = reverse('admin:trips_user_changelist')
        self.client.post(url, {
            'action': 'deactivate_selected',
            '_selected_action': [self.boss.pk, self.traveler.pk], 'index': 0,
        })
        self.boss.refresh_from_db()
        self.traveler.refresh_from_db()
        self.assertTrue(self.boss.is_active)
        self.assertFalse(self.traveler.is_active)

    # --- Ιστορικό: μόνο ανάγνωση ---
    def test_auditlog_is_read_only_in_admin(self):
        log_action(self.manager, 'Δοκιμή')
        log = AuditLog.objects.get()
        self.assertEqual(self.client.get(reverse('admin:trips_auditlog_add')).status_code, 403)
        change = reverse('admin:trips_auditlog_change', args=[log.pk])
        self.assertEqual(self.client.get(change).status_code, 200)
        self.assertEqual(self.client.post(change, {'action': 'hack'}).status_code, 403)
        delete = reverse('admin:trips_auditlog_delete', args=[log.pk])
        self.assertEqual(self.client.get(delete).status_code, 403)
        log.refresh_from_db()
        self.assertEqual(log.action, 'Δοκιμή')

    # --- Κάθε αλλαγή από το admin καταγράφεται ---
    def test_admin_project_change_is_logged_with_before_and_after(self):
        url = reverse('admin:trips_project_change', args=[self.project.pk])
        self.client.post(url, {
            'code': 'PRJ01', 'name': 'Νέο όνομα', 'grant_agreement': '777', 'is_active': 'on',
        })
        log = AuditLog.objects.order_by('-id').first()
        self.assertEqual(log.user, self.boss)
        self.assertIn('admin', log.action)
        self.assertEqual(log.comment, 'Από το Django admin')
        changes = json.loads(log.changes)
        self.assertEqual(changes['name']['after'], 'Νέο όνομα')
        self.assertEqual(changes['grant_agreement'], {'before': None, 'after': '777'})
        self.assertNotIn('code', changes)

    def test_admin_creation_is_logged(self):
        self.client.post(reverse('admin:trips_project_add'), {
            'code': 'ALFIE', 'name': 'Alfie', 'grant_agreement': '99', 'is_active': 'on',
        })
        log = AuditLog.objects.order_by('-id').first()
        self.assertIn('Δημιουργία από admin', log.action)
        self.assertEqual(json.loads(log.changes)['code']['after'], 'ALFIE')

    def test_admin_expense_edit_is_logged(self):
        expense = self.make_expense()
        url = reverse('admin:trips_expense_change', args=[expense.pk])
        self.client.post(url, self.expense_form_data(expense, description='Από admin'))
        log = AuditLog.objects.order_by('-id').first()
        self.assertEqual(log.user, self.boss)
        self.assertEqual(
            json.loads(log.changes), {'description': {'before': None, 'after': 'Από admin'}}
        )

    # --- Εμφάνιση ---
    def test_expense_list_shows_trip_traveler_category_amount_and_filters(self):
        self.make_expense()
        page = self.client.get(reverse('admin:trips_expense_changelist'))
        self.assertContains(page, 'TRIP01')
        self.assertContains(page, 'traveler1')
        self.assertContains(page, 'Διαμονή')
        self.assertContains(page, '100.00 EUR')
        self.assertContains(page, 'Σε εκκρεμότητα')
        self.assertContains(page, 'status__exact')

    def test_settlement_is_not_in_admin_but_auditlog_is(self):
        index = self.client.get(reverse('admin:index'))
        self.assertNotContains(index, '/trips/settlement/')
        self.assertContains(index, '/trips/auditlog/')

    def test_models_and_fields_have_greek_names(self):
        models_ = (Project, Category, AuditLog, Expense, AdvancePayment,
                   Trip, Settlement, CompanySettings)
        for model in models_:
            self.assertIsNone(re.search('[A-Za-z]', str(model._meta.verbose_name)), model)
            self.assertIsNone(re.search('[A-Za-z]', str(model._meta.verbose_name_plural)), model)
            for field in model._meta.concrete_fields:
                if field.primary_key:
                    continue
                self.assertNotEqual(
                    str(field.verbose_name), field.name.replace('_', ' '), (model, field.name))
        self.assertEqual(str(User._meta.get_field('role').verbose_name), 'Ρόλος')
        self.assertEqual(str(User._meta.get_field('is_active').verbose_name), 'Ενεργός')  

class AccessMatrixTestCase(BaseTripTestCase):
    """Όλες οι σελίδες διαχείρισης: ταξιδιώτης 403, manager 200, ανώνυμος στο login."""

    def page_urls(self):
        return [
            reverse('trips:project_list'),
            reverse('trips:project_add'),
            reverse('trips:project_edit', args=[self.project.pk]),
            reverse('trips:category_list'),
            reverse('trips:category_add'),
            reverse('trips:category_edit', args=[self.category.pk]),
            reverse('trips:user_list'),
            reverse('trips:company_edit'),
            reverse('trips:add_advance', args=[self.trip.pk]),
        ]

    def toggle_urls(self):
        return [
            reverse('trips:project_toggle', args=[self.project.pk]),
            reverse('trips:category_toggle', args=[self.category.pk]),
            reverse('trips:user_toggle', args=[self.other_traveler.pk]),
        ]

    def test_traveler_gets_403_on_every_management_page(self):
        self.client.login(username='traveler1', password='test-pass-123')
        for url in self.page_urls():
            self.assertEqual(self.client.get(url).status_code, 403, url)
        for url in self.toggle_urls():
            self.assertEqual(self.client.post(url).status_code, 403, url)

    def test_manager_can_open_every_management_page(self):
        self.client.login(username='manager1', password='test-pass-123')
        for url in self.page_urls():
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_anonymous_is_redirected_to_login_everywhere(self):
        for url in self.page_urls():
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn('/accounts/login/', response['Location'], url)
        for url in self.toggle_urls():
            response = self.client.post(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn('/accounts/login/', response['Location'], url)

    def test_traveler_cannot_change_project_or_category_by_post(self):
        self.client.login(username='traveler1', password='test-pass-123')
        response = self.client.post(
            reverse('trips:project_edit', args=[self.project.pk]),
            {'code': 'PRJ01', 'name': 'Χακαρισμένο', 'is_active': 'on'},
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            reverse('trips:category_edit', args=[self.category.pk]),
            {'name': 'Χακαρισμένη', 'is_active': 'on'},
        )
        self.assertEqual(response.status_code, 403)
        self.project.refresh_from_db()
        self.category.refresh_from_db()
        self.assertEqual(self.project.name, 'Ερευνητικό Έργο Α')
        self.assertEqual(self.category.name, 'Διαμονή')
        self.assertEqual(AuditLog.objects.count(), 0)


class AdminImmutabilityTestCase(BaseTripTestCase):
    def setUp(self):
        super().setUp()
        User.objects.create_superuser('boss', password='test-pass-123')
        self.client.login(username='boss', password='test-pass-123')

    def test_auditlog_cannot_be_bulk_deleted_from_admin(self):
        log_action(self.manager, 'Δοκιμή')
        log = AuditLog.objects.get()
        url = reverse('admin:trips_auditlog_changelist')
        self.client.post(url, {
            'action': 'delete_selected', '_selected_action': [log.pk], 'post': 'yes',
        })
        self.assertEqual(AuditLog.objects.count(), 1)

    def test_expenses_cannot_be_bulk_deleted_from_admin(self):
        expense = self.make_expense()
        url = reverse('admin:trips_expense_changelist')
        self.client.post(url, {
            'action': 'delete_selected', '_selected_action': [expense.pk], 'post': 'yes',
        })
        self.assertTrue(Expense.objects.filter(pk=expense.pk).exists())

class ProjectSettingsTestCase(TestCase):
    def test_no_missing_migrations(self):
        try:
            call_command('makemigrations', check=True, dry_run=True, verbosity=0)
        except SystemExit:
            self.fail('Υπάρχουν αλλαγές μοντέλων χωρίς migration. Τρέξε makemigrations και ανέβασέ το.')

    def test_language_and_timezone_are_greek(self):
        self.assertEqual(settings.LANGUAGE_CODE, 'el')
        self.assertEqual(settings.TIME_ZONE, 'Europe/Athens')  

class TravelerAdminAccessTestCase(BaseTripTestCase):
    def test_traveler_cannot_be_staff_or_superuser_on_create(self):
        user = User.objects.create_user(
            'sneaky', password='test-pass-123', role='traveler',
            is_staff=True, is_superuser=True,
        )
        user.refresh_from_db()
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_demoting_to_traveler_removes_staff_status(self):
        user = User.objects.create_user(
            'mgr2', password='test-pass-123', role='manager', is_staff=True
        )
        self.assertTrue(User.objects.get(pk=user.pk).is_staff)
        user.role = 'traveler'
        user.save()
        user.refresh_from_db()
        self.assertFalse(user.is_staff)

    def test_manager_keeps_staff_status(self):
        user = User.objects.create_user(
            'mgr3', password='test-pass-123', role='manager', is_staff=True
        )
        user.refresh_from_db()
        self.assertTrue(user.is_staff)

    def test_createsuperuser_creates_a_manager_who_stays_superuser(self):
        boss = User.objects.create_superuser('boss', password='test-pass-123')
        self.assertEqual(boss.role, 'manager')
        self.client.login(username='boss', password='test-pass-123')  # ενημερώνει last_login
        boss.refresh_from_db()
        self.assertTrue(boss.is_superuser)
        self.assertTrue(boss.is_staff)

    def test_traveler_is_redirected_to_login_when_opening_admin(self):
        self.client.login(username='traveler1', password='test-pass-123')
        response = self.client.get(reverse('admin:index'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/admin/login/', response['Location'])

    def test_traveler_cannot_open_admin_model_pages(self):
        self.client.login(username='traveler1', password='test-pass-123')
        for name in ('trips_trip_changelist', 'trips_expense_changelist', 'trips_user_changelist'):
            response = self.client.get(reverse(f'admin:{name}'))
            self.assertEqual(response.status_code, 302, name)

class ReopenApprovedExpenseTestCase(BaseTripTestCase):
    def approved_expense(self, status='APPROVED'):
        return Expense.objects.create(
            trip=self.trip, category=self.category, date=date(2026, 11, 19),
            amount_in_currency=Decimal('100.00'),
            corporate_paid=Decimal('60.00'), traveler_paid=Decimal('40.00'),
            status=status,
        )

    def payload(self, **overrides):
        data = {
            'category': self.category.pk, 'date': '2026-11-19',
            'amount_in_currency': '100', 'currency': 'EUR',
            'exchange_rate': '1.000000', 'corporate_paid': '60',
            'traveler_paid': '40', 'description': 'Δοκιμή',
        }
        data.update(overrides)
        return data

    def edit(self, expense, **overrides):
        self.client.login(username='manager1', password='test-pass-123')
        return self.client.post(
            reverse('trips:expense_edit', args=[expense.pk]),
            self.payload(**overrides), follow=True,
        )

    def test_changing_amounts_reopens_approved_expense(self):
        expense = self.approved_expense()
        response = self.edit(expense, amount_in_currency='150', traveler_paid='90')
        expense.refresh_from_db()
        self.assertEqual(expense.status, 'PENDING')
        self.assertFalse(expense.is_approved)
        self.assertEqual(expense.amount_in_currency, Decimal('150.00'))
        self.assertContains(response, 'επέστρεψε')
        self.assertContains(response, 'alert-warning')

    def test_reopening_is_logged_with_status_change(self):
        expense = self.approved_expense()
        self.edit(expense, amount_in_currency='150', traveler_paid='90')
        log = AuditLog.objects.order_by('-id').first()
        self.assertEqual(log.user, self.manager)
        self.assertIn('Επιστροφή σε εκκρεμότητα', log.comment)
        self.assertEqual(
            json.loads(log.changes)['status'], {'before': 'APPROVED', 'after': 'PENDING'}
        )

    def test_changing_only_the_payment_split_also_reopens(self):
        expense = self.approved_expense()
        self.edit(expense, corporate_paid='50', traveler_paid='50')
        expense.refresh_from_db()
        self.assertEqual(expense.status, 'PENDING')

    def test_changing_only_the_description_keeps_approval(self):
        expense = self.approved_expense()
        response = self.edit(expense, description='Νέα περιγραφή')
        expense.refresh_from_db()
        self.assertEqual(expense.status, 'APPROVED')
        self.assertTrue(expense.is_approved)
        self.assertNotContains(response, 'επέστρεψε')

    def test_saving_without_changes_keeps_approval_and_adds_no_log(self):
        expense = self.approved_expense()
        self.edit(expense,description='')
        expense.refresh_from_db()
        self.assertEqual(expense.status, 'APPROVED')
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_pending_and_rejected_expenses_keep_their_status(self):
        for status in ('PENDING', 'REJECTED'):
            expense = self.approved_expense(status=status)
            self.edit(expense, amount_in_currency='150', traveler_paid='90')
            expense.refresh_from_db()
            self.assertEqual(expense.status, status)


class MessageColorTestCase(BaseTripTestCase):
    def test_message_tags_set_the_alert_color(self):
        self.client.login(username='manager1', password='test-pass-123')
        response = self.client.post(
            reverse('trips:company_edit'),
            {'name': 'Catalink Ltd', 'vat_number': ''}, follow=True,
        )
        self.assertContains(response, 'alert-success')
        self.assertNotContains(response, 'alert-warning')   

class CompanyAuditTestCase(BaseTripTestCase):
    def test_company_change_is_logged_with_before_and_after(self):
        self.client.login(username='manager1', password='test-pass-123')
        self.client.post(
            reverse('trips:company_edit'),
            {'name': 'Catalink Ltd', 'vat_number': '123456789'},
        )
        log = AuditLog.objects.order_by('-id').first()
        self.assertEqual(log.user, self.manager)
        self.assertIn('Αλλαγή στοιχείων εταιρείας', log.action)
        self.assertEqual(
            json.loads(log.changes),
            {'vat_number': {'before': None, 'after': '123456789'}},
        )

    def test_saving_company_without_change_is_not_logged(self):
        self.client.login(username='manager1', password='test-pass-123')
        self.client.post(
            reverse('trips:company_edit'), {'name': 'Catalink Ltd', 'vat_number': ''}
        )
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_denied_company_edit_leaves_no_log(self):
        self.client.login(username='traveler1', password='test-pass-123')
        self.client.post(
            reverse('trips:company_edit'), {'name': 'Χακαρισμένο', 'vat_number': '1'}
        )
        self.assertEqual(AuditLog.objects.count(), 0)                                                                     
