from django.urls import path
from . import views

app_name = 'trips'

urlpatterns = [
    path('', views.trip_list, name='trip_list'),
    path('trip/<int:pk>/', views.trip_detail, name='trip_detail'),
    path('trip/<int:trip_pk>/expense/add/', views.add_expense, name='add_expense'),
    path('trip/<int:trip_pk>/advance/add/', views.add_advance, name='add_advance'),
    path('trip/add/', views.add_trip, name='add_trip'),
    path('projects/', views.project_list, name='project_list'),
    path('projects/add/', views.project_edit, name='project_add'),
    path('projects/<int:pk>/edit/', views.project_edit, name='project_edit'),
    path('projects/<int:pk>/toggle/', views.project_toggle, name='project_toggle'),
    path('categories/', views.category_list, name='category_list'),
    path('categories/add/', views.category_edit, name='category_add'),
    path('categories/<int:pk>/edit/', views.category_edit, name='category_edit'),
    path('categories/<int:pk>/toggle/', views.category_toggle, name='category_toggle'),
    path('users/', views.user_list, name='user_list'),
    path('users/<int:pk>/toggle/', views.user_toggle, name='user_toggle'),
    path('company/', views.company_edit, name='company_edit'),
    
    # Νέα URLs για Επεξεργασία & Διαγραφή Εξόδων
    path('expense/<int:pk>/edit/', views.expense_edit, name='expense_edit'),
    path('expense/<int:pk>/delete/', views.expense_delete, name='expense_delete'),
    
    # Νέα URLs για Επεξεργασία & Διαγραφή Προκαταβολών
    path('advance/<int:pk>/edit/', views.advance_edit, name='advance_edit'),
    path('advance/<int:pk>/delete/', views.advance_delete, name='advance_delete'),
    path('expense/<int:pk>/approve/', views.expense_approve, name='expense_approve'),
    path('expense/<int:pk>/reject/', views.expense_reject, name='expense_reject'),
]