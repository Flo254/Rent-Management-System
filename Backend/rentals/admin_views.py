from django.contrib.auth import get_user_model
from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Sum
from django.shortcuts import render

from .models import (
    Booking, MaintenanceRequest, Payment, Property, PropertyReview,
    RentCharge, ServiceReview, Tenancy, Unit,
)
from .api.views import dashboard_monthly_activity


@staff_member_required
def dashboard(request):
    User = get_user_model()
    context = admin.site.each_context(request)
    monthly_activity = dashboard_monthly_activity(request.user)
    activity_max = max(
        1,
        *(item['payment_count'] for item in monthly_activity),
        *(item['bookings'] for item in monthly_activity),
    )
    for item in monthly_activity:
        item['payment_height'] = max(3, round(item['payment_count'] / activity_max * 100))
        item['booking_height'] = max(3, round(item['bookings'] / activity_max * 100))
    context.update({
        'user_count': User.objects.count(),
        'landlord_count': User.objects.filter(profile__role='LANDLORD').count(),
        'tenant_count': User.objects.filter(profile__role='TENANT').count(),
        'property_count': Property.objects.count(),
        'published_count': Property.objects.filter(is_published=True).count(),
        'unit_count': Unit.objects.count(),
        'vacant_count': Unit.objects.filter(is_occupied=False).count(),
        'active_tenancies': Tenancy.objects.filter(status='ACTIVE').count(),
        'pending_bookings': Booking.objects.filter(status='PENDING').count(),
        'open_maintenance': MaintenanceRequest.objects.exclude(status__in=['RESOLVED', 'CLOSED']).count(),
        'successful_payments': Payment.objects.filter(status='SUCCESS').aggregate(total=Sum('amount'))['total'] or 0,
        'unpaid_charges': RentCharge.objects.filter(is_paid=False).count(),
        'reported_review_count': (
            PropertyReview.objects.filter(is_reported=True).count()
            + ServiceReview.objects.filter(is_reported=True).count()
        ),
        'monthly_activity': monthly_activity,
        'recent_payments': Payment.objects.select_related('tenant', 'tenancy__unit').order_by('-paid_at')[:8],
        'recent_bookings': Booking.objects.select_related('tenant', 'unit').order_by('-created_at')[:8],
        'recent_maintenance': MaintenanceRequest.objects.select_related('tenancy__tenant', 'tenancy__unit').order_by('-created_at')[:8],
    })
    return render(request, 'admin/staff_dashboard.html', context)
