from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .auth import (
    csrf_token, google_login_callback, google_login_start, login_view,
    logout_view, profile_photo_view, profile_view, register_view, resend_verification,
    session_view, verify_email,
)
from rentals.views import mpesa_callback
from .views import (
    BookingViewSet, MaintenanceViewSet, PaymentViewSet, PropertyImageViewSet,
    PropertyViewSet,
    TenancyViewSet, UnitViewSet, dashboard_summary, mark_notification_read,
    deposit_ledger, landlord_tenants, mpesa_initiate,
    mpesa_transaction_status, notifications, record_payment,
    rent_charges, service_provider_detail, service_providers,
    month_end_rent_reminders,
    property_image, reviews_center,
)

router = DefaultRouter()
router.register('properties', PropertyViewSet, basename='property')
router.register('property-images', PropertyImageViewSet, basename='property-image')
router.register('units', UnitViewSet, basename='unit')
router.register('tenancies', TenancyViewSet, basename='tenancy')
router.register('bookings', BookingViewSet, basename='booking')
router.register('payments', PaymentViewSet, basename='payment')
router.register('maintenance', MaintenanceViewSet, basename='maintenance')

urlpatterns = [
    path('auth/csrf/', csrf_token, name='api_csrf'),
    path('auth/login/', login_view, name='api_login'),
    path('auth/logout/', logout_view, name='api_logout'),
    path('auth/register/', register_view, name='api_register'),
    path('auth/resend-verification/', resend_verification, name='api_resend_verification'),
    path('auth/verify-email/<str:uidb64>/<str:token>/', verify_email, name='api_verify_email'),
    path('auth/session/', session_view, name='api_session'),
    path('auth/profile/', profile_view, name='api_profile'),
    path('auth/profile-photo/', profile_photo_view, name='api_profile_photo'),
    path('auth/google/start/', google_login_start, name='api_google_start'),
    path('auth/google/callback/', google_login_callback, name='api_google_callback'),
    path('dashboard/', dashboard_summary, name='api_dashboard'),
    path('cron/month-end-rent-reminders/', month_end_rent_reminders, name='api_month_end_rent_reminders'),
    path(
        'properties/<int:property_id>/images/<int:image_id>/',
        property_image,
        name='api_property_image',
    ),
    path('landlord/tenants/', landlord_tenants, name='api_landlord_tenants'),
    path('payments/record/', record_payment, name='api_record_payment'),
    path('payments/mpesa/initiate/', mpesa_initiate, name='api_mpesa_initiate'),
    path('payments/mpesa/callback/', mpesa_callback, name='api_mpesa_callback'),
    path('payments/mpesa/<str:checkout_id>/', mpesa_transaction_status, name='api_mpesa_status'),
    path('rent-charges/', rent_charges, name='api_rent_charges'),
    path('deposits/', deposit_ledger, name='api_deposits'),
    path('service-providers/', service_providers, name='api_service_providers'),
    path('service-providers/<int:provider_id>/', service_provider_detail, name='api_service_provider_detail'),
    path('notifications/', notifications, name='api_notifications'),
    path('reviews/', reviews_center, name='api_reviews'),
    path('notifications/<int:notification_id>/read/', mark_notification_read, name='api_notification_read'),
    path('', include(router.urls)),
]
