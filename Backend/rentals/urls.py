
from django.urls import path, reverse_lazy
from django.contrib.auth import views as auth_views
from . import views

app_name = 'rentals'

urlpatterns = [
    # ============================================================
    # PUBLIC
    # ============================================================
    path('', views.home, name='home'),
    path('properties/', views.property_list, name='property_list'),
    path(
        'properties/<int:property_id>/',
        views.property_detail,
        name='property_detail',
    ),
    path('properties/<int:property_id>/reviews/', views.submit_property_review, name='property_review'),
    path('reviews/<str:review_kind>/<int:review_id>/report/', views.report_review, name='report_review'),
    path('reviews/<str:review_kind>/<int:review_id>/reply/', views.reply_to_review, name='reply_to_review'),
    path('reviews/moderation/', views.review_moderation, name='review_moderation'),

    # ============================================================
    # AUTHENTICATION
    # ============================================================
    path('accounts/login/', views.login_view, name='login'),
    path('accounts/register/', views.register_view, name='register'),
    path('accounts/logout/', views.logout_view, name='logout'),
    path('accounts/profile/', views.profile_view, name='profile'),

    # Password change — Django's built-in views, styled by us
    path(
        'accounts/password-change/',
        auth_views.PasswordChangeView.as_view(
            template_name='accounts/password_change.html',
            success_url=reverse_lazy('rentals:password_change_done'),
        ),
        name='password_change',
    ),
    path(
        'accounts/password-change/done/',
        auth_views.PasswordChangeDoneView.as_view(
            template_name='accounts/password_change_done.html',
        ),
        name='password_change_done',
    ),

    # ============================================================
    # LANDLORD
    # ============================================================
    path(
        'landlord/dashboard/',
        views.landlord_dashboard,
        name='landlord_dashboard',
    ),
    path('landlord/properties/', views.landlord_property_list, name='landlord_property_list'),
    path('landlord/properties/add/', views.property_create, name='property_create'),
    path('landlord/properties/<int:property_id>/', views.landlord_property_detail, name='landlord_property_detail'),
    path('landlord/properties/<int:property_id>/edit/', views.property_edit, name='property_edit'),
    path('landlord/properties/<int:property_id>/delete/', views.property_delete, name='property_delete'),
    path('landlord/properties/<int:property_id>/units/add/', views.unit_create, name='unit_create'),
    path('landlord/properties/<int:property_id>/units/<int:unit_id>/edit/', views.unit_edit, name='unit_edit'),
    path('landlord/tenancies/', views.tenancy_list, name='tenancy_list'),
    path('landlord/tenancies/add/', views.tenancy_create, name='tenancy_create'),
    path('landlord/tenancies/<int:tenancy_id>/edit/', views.tenancy_edit, name='tenancy_edit'),
    path('landlord/tenancies/<int:tenancy_id>/delete/', views.tenancy_delete, name='tenancy_delete'),
    path('landlord/tenancies/<int:tenancy_id>/end/', views.end_tenancy, name='end_tenancy'),
    path('landlord/payments/', views.landlord_payments, name='landlord_payments'),
    path('landlord/payments/record/', views.record_payment, name='record_payment'),
    path('landlord/rent-charges/generate/', views.generate_monthly_charges, name='generate_monthly_charges'),
    path('landlord/deposits/', views.deposit_list, name='deposit_list'),
    path('landlord/deposits/<int:tenancy_id>/deduct/', views.add_deposit_deduction, name='add_deposit_deduction'),
    path('landlord/bookings/', views.booking_list, name='landlord_bookings'),
    path('landlord/bookings/<int:booking_id>/approve/', views.approve_booking, name='approve_booking'),
    path('landlord/bookings/<int:booking_id>/reject/', views.reject_booking, name='reject_booking'),
    path('landlord/maintenance/<int:maintenance_id>/', views.maintenance_detail, name='maintenance_detail'),
    path('landlord/providers/', views.provider_list, name='provider_list'),

    # ============================================================
    # TENANT
    # ============================================================
    path(
        'tenant/dashboard/',
        views.tenant_dashboard,
        name='tenant_dashboard',
    ),
    path('tenant/payments/', views.tenant_payments, name='tenant_payments'),
    path('tenant/statements/<int:tenancy_id>/', views.tenant_statement, name='tenant_statement'),
    path('tenant/service-providers/', views.tenant_provider_list, name='tenant_provider_list'),
    path('tenant/reviews/', views.tenant_reviews, name='tenant_reviews'),
    path('tenant/reviews/<int:tenancy_id>/<str:review_kind>/', views.save_tenancy_review, name='save_tenancy_review'),

    # ============================================================
    # BOOKINGS
    # ============================================================
    path('bookings/', views.booking_list, name='booking_list'),
    path('bookings/request/', views.create_booking, name='create_booking'),
    path('bookings/<int:booking_id>/cancel/', views.cancel_booking, name='cancel_booking'),

    # ============================================================
    # PAYMENTS
    # ============================================================
    path('payments/', views.tenant_payments, name='payment_history'),
    path('payments/mpesa/initiate/', views.initiate_mpesa_payment, name='mpesa_initiate'),
    path('payments/mpesa/callback/', views.mpesa_callback, name='mpesa_callback'),
    path('payments/mpesa/status/<str:checkout_id>/', views.mpesa_status, name='mpesa_status'),

    # Maintenance and notifications
    path('maintenance/', views.maintenance_list, name='maintenance_list'),
    path('maintenance/report/', views.create_maintenance, name='create_maintenance'),
    path('notifications/', views.notification_list, name='notification_list'),
    path('notifications/<int:notification_id>/read/', views.notification_mark_read, name='notification_mark_read'),
]
