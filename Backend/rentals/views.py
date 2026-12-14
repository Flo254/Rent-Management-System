from django.shortcuts import render, redirect, get_object_or_404
from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction as db_transaction
from django.db.models import Avg, Count, Min, Q, Sum
from django.http import Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from decimal import Decimal, InvalidOperation
from datetime import date
import uuid

from .forms import (
    LoginForm, RegistrationForm, ProfileForm, PropertyForm, UnitForm,
    PropertyImageForm, TenancyForm, BookingForm, ManualPaymentForm,
    DepositDeductionForm, MaintenanceForm, ServiceProviderForm,
)
from .permissions import landlord_or_caretaker_required, tenant_required
from .models import (
    Property, Unit, PropertyImage, Tenancy, Booking, RentCharge, Payment,
    DepositTransaction, MaintenanceRequest, ServiceProvider, Notification,
    MpesaTransaction, PropertyReview, PropertyView, ServiceReview,
)
from .notification_utils import notify, notify_service_provider
from .accounting import deposit_outstanding_for, ensure_rent_charges_through_today


# ============================================================
# PUBLIC PAGES
# ============================================================

def home(request):
    featured_properties = Property.objects.filter(
        is_published=True,
    ).annotate(
        vacant_unit_count=Count('units', filter=Q(units__is_occupied=False)),
        starting_rent=Min(
            'units__monthly_rent',
            filter=Q(units__is_occupied=False),
        ),
    ).prefetch_related('images')[:3]
    return render(request, 'home.html', {
        'featured_properties': featured_properties,
    })


def _dashboard_monthly_chart_data(user):
    from .api.views import dashboard_monthly_activity

    activity = dashboard_monthly_activity(user)
    maximum = max(
        1,
        *(float(max(item['payments'], item['charges'])) for item in activity),
    )
    for item in activity:
        item['payments_height'] = round(float(item['payments']) / maximum * 100)
        item['charges_height'] = round(float(item['charges']) / maximum * 100)
    return activity


def property_list(request):
    properties = Property.objects.filter(is_published=True).prefetch_related('units', 'images')
    location = request.GET.get('location', '').strip()
    property_type = request.GET.get('property_type', '').strip()
    max_rent = request.GET.get('max_rent', '').strip()
    search_error = ''
    if location:
        properties = properties.filter(Q(county__icontains=location) | Q(town__icontains=location) | Q(location__icontains=location))

    unit_filters = {}
    if property_type:
        unit_filters['units__unit_type'] = property_type.upper()
    if max_rent:
        try:
            maximum_rent = Decimal(max_rent)
        except InvalidOperation:
            search_error = 'Enter a valid maximum rent.'
        else:
            if not maximum_rent.is_finite() or maximum_rent < 0:
                search_error = 'Enter a valid maximum rent.'
            else:
                unit_filters['units__monthly_rent__lte'] = maximum_rent

    if search_error:
        properties = properties.none()
    elif unit_filters:
        properties = properties.filter(**unit_filters)

    return render(request, 'properties/property_list.html', {
        'properties': properties.distinct(),
        'location': location,
        'property_type': property_type.upper(),
        'max_rent': max_rent,
        'search_error': search_error,
    })


def property_detail(request, property_id):
    prop = get_object_or_404(
        Property.objects.prefetch_related('units', 'images').annotate(
            average_rating=Avg('reviews__rating', filter=Q(reviews__is_hidden=False)),
        ),
        pk=property_id,
        is_published=True,
    )
    if not request.session.session_key:
        request.session.create()
    PropertyView.objects.get_or_create(property=prop, session_key=request.session.session_key)
    reviews = prop.reviews.filter(is_hidden=False).select_related('tenant', 'tenancy', 'responded_by')
    rating_breakdown = [
        {
            'rating': rating,
            'count': reviews.filter(rating=rating).count(),
        }
        for rating in range(5, 0, -1)
    ]
    service_reviews = ServiceReview.objects.filter(
        tenancy__unit__property=prop,
        is_hidden=False,
    ).select_related('tenancy__tenant', 'responded_by')
    review_tenancies = Tenancy.objects.none()
    if (
        request.user.is_authenticated
        and getattr(getattr(request.user, 'profile', None), 'role', '') == 'TENANT'
    ):
        review_tenancies = Tenancy.objects.filter(
            tenant=request.user,
            unit__property=prop,
        ).select_related('property_review', 'service_review').order_by('-start_date')
    return render(request, 'properties/property_detail.html', {
        'property': prop,
        'average_rating': prop.average_rating,
        'review_count': reviews.count(),
        'rating_breakdown': rating_breakdown,
        'service_average_rating': service_reviews.aggregate(value=Avg('rating'))['value'],
        'service_review_count': service_reviews.count(),
        'view_count': prop.view_records.count(),
        'reviews': reviews,
        'service_reviews': service_reviews,
        'can_review': review_tenancies.exists(),
        'review_tenancies': review_tenancies,
    })


@tenant_required
@require_POST
def submit_property_review(request, property_id):
    prop = get_object_or_404(Property, pk=property_id, is_published=True)
    tenancy = get_object_or_404(
        Tenancy,
        pk=request.POST.get('tenancy'),
        tenant=request.user,
        unit__property=prop,
    )
    if not Tenancy.objects.filter(pk=tenancy.pk).exists():
        messages.error(request, 'You need a tenancy at this property to leave a review.')
        return redirect('rentals:property_detail', property_id=prop.pk)
    try:
        rating = int(request.POST.get('rating', ''))
    except (TypeError, ValueError):
        rating = 0
    review_text = request.POST.get('review', '').strip()
    if rating not in range(1, 6):
        messages.error(request, 'Choose a rating from 1 to 5 stars.')
    else:
        PropertyReview.objects.update_or_create(
            tenancy=tenancy,
            defaults={
                'property': prop,
                'tenant': request.user,
                'rating': rating,
                'review': review_text,
            },
        )
        messages.success(request, 'Your property review has been saved.')
    return redirect('rentals:property_detail', property_id=prop.pk)


@tenant_required
def tenant_reviews(request):
    tenancies = Tenancy.objects.filter(tenant=request.user).select_related(
        'unit__property', 'property_review', 'service_review',
    ).order_by('-start_date')
    return render(request, 'tenant/reviews.html', {'tenancies': tenancies})


@tenant_required
@require_POST
def save_tenancy_review(request, tenancy_id, review_kind):
    tenancy = get_object_or_404(
        Tenancy.objects.select_related('unit__property'),
        pk=tenancy_id,
        tenant=request.user,
    )
    if review_kind not in ('property', 'service'):
        raise Http404
    try:
        rating = int(request.POST.get('rating', ''))
    except (TypeError, ValueError):
        rating = 0
    review_text = request.POST.get('review', '').strip()
    if rating not in range(1, 6):
        messages.error(request, 'Choose a rating from 1 to 5 stars.')
    else:
        if review_kind == 'property':
            PropertyReview.objects.update_or_create(
                tenancy=tenancy,
                defaults={
                    'property': tenancy.unit.property,
                    'tenant': request.user,
                    'rating': rating,
                    'review': review_text,
                },
            )
        else:
            ServiceReview.objects.update_or_create(
                tenancy=tenancy,
                defaults={'rating': rating, 'review': review_text},
            )
        messages.success(request, f'Your {review_kind} review has been saved.')
    next_url = request.POST.get('next', '')
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect('rentals:tenant_reviews')


@login_required
@require_POST
def reply_to_review(request, review_kind, review_id):
    if review_kind == 'property':
        review = get_object_or_404(PropertyReview.objects.select_related('property'), pk=review_id)
        prop = review.property
    elif review_kind == 'service':
        review = get_object_or_404(ServiceReview.objects.select_related('tenancy__unit__property'), pk=review_id)
        prop = review.tenancy.unit.property
    else:
        raise Http404
    is_landlord = (
        getattr(getattr(request.user, 'profile', None), 'role', '') == 'LANDLORD'
        and prop.landlord_id == request.user.id
    )
    if not request.user.is_staff and not is_landlord:
        raise Http404
    response_text = request.POST.get('response', '').strip()
    if not response_text:
        messages.error(request, 'Enter a response before saving.')
    else:
        review.landlord_response = response_text
        review.responded_by = request.user
        review.save(update_fields=['landlord_response', 'responded_by', 'updated_at'])
        messages.success(request, 'Your response has been saved.')
    if request.user.is_staff:
        return redirect('rentals:review_moderation')
    return redirect('rentals:landlord_property_detail', property_id=prop.pk)


@login_required
@require_POST
def report_review(request, review_kind, review_id):
    if review_kind == 'property':
        review = get_object_or_404(PropertyReview, pk=review_id)
    elif review_kind == 'service':
        review = get_object_or_404(ServiceReview, pk=review_id)
    else:
        raise Http404
    tenant_id = review.tenant_id if review_kind == 'property' else review.tenancy.tenant_id
    if tenant_id == request.user.id:
        messages.error(request, 'You cannot report your own review.')
    else:
        review.is_reported = True
        review.save(update_fields=['is_reported'])
        messages.success(request, 'The review has been reported to the admin team.')
    return redirect(request.META.get('HTTP_REFERER') or 'rentals:home')


@login_required
def review_moderation(request):
    if not request.user.is_staff:
        raise Http404
    property_reviews = PropertyReview.objects.filter(is_reported=True).select_related(
        'tenant', 'property', 'tenancy',
    ).order_by('is_hidden', '-created_at')
    service_reviews = ServiceReview.objects.filter(is_reported=True).select_related(
        'tenancy__tenant', 'tenancy__unit__property',
    ).order_by('is_hidden', '-created_at')
    if request.method == 'POST':
        review_kind = request.POST.get('kind')
        review_id = request.POST.get('review_id')
        model = PropertyReview if review_kind == 'property' else ServiceReview if review_kind == 'service' else None
        if model is None:
            raise Http404
        review = get_object_or_404(model, pk=review_id, is_reported=True)
        review.is_hidden = request.POST.get('action') == 'hide'
        review.save(update_fields=['is_hidden'])
        messages.success(request, 'Review moderation status updated.')
        return redirect('rentals:review_moderation')
    return render(request, 'admin/review_moderation.html', {
        'property_reviews': property_reviews,
        'service_reviews': service_reviews,
    })


# ============================================================
# AUTHENTICATION
# ============================================================

def login_view(request):
    if request.user.is_authenticated:
        return _redirect_by_role(request.user)

    if request.method == 'POST':
        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            messages.success(
                request,
                f'Welcome back, {user.first_name or user.username}!'
            )
            return _redirect_by_role(user)
    else:
        form = LoginForm(request)

    return render(request, 'accounts/login.html', {'form': form})


def register_view(request):
    if request.user.is_authenticated:
        return _redirect_by_role(request.user)

    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            user.profile.email_verified = not settings.EMAIL_VERIFICATION_REQUIRED
            user.profile.save(update_fields=['email_verified'])
            email_sent = False
            if settings.EMAIL_VERIFICATION_REQUIRED:
                from .api.auth import _send_verification_email
                email_sent = _send_verification_email(user, request)
            messages.success(
                request,
                'Account created. You can sign in now. A verification email was also sent.'
                if email_sent else
                'Account created. You can sign in now.',
            )
            return redirect('rentals:login')
    else:
        form = RegistrationForm()

    return render(request, 'accounts/register.html', {'form': form})


def logout_view(request):
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('rentals:home')


def _redirect_by_role(user):
    """Send the user to the right dashboard after login/registration."""
    if user.is_staff or user.is_superuser:
        return redirect('staff_dashboard')
    role = getattr(getattr(user, 'profile', None), 'role', 'TENANT')
    if role in ('LANDLORD', 'CARETAKER'):
        return redirect('rentals:landlord_dashboard')
    return redirect('rentals:tenant_dashboard')


# ============================================================
# PROFILE
# ============================================================

@login_required
def profile_view(request):
    if request.method == 'POST':
        form = ProfileForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            email_changed = (
                form.cleaned_data['email'].lower() != request.user.email.lower()
            )
            form.save()
            if email_changed and settings.EMAIL_VERIFICATION_REQUIRED:
                request.user.profile.email_verified = False
                request.user.profile.save(update_fields=['email_verified'])
                from .api.auth import _send_verification_email
                email_sent = _send_verification_email(request.user, request)
                messages.success(
                    request,
                    'Profile updated. Verify your new email address before signing in again.'
                    if email_sent else
                    'Profile updated, but the verification email could not be sent. Please request another one.',
                )
            else:
                if email_changed:
                    request.user.profile.email_verified = True
                    request.user.profile.save(update_fields=['email_verified'])
                messages.success(request, 'Your profile has been updated.')
            return redirect('rentals:profile')
    else:
        form = ProfileForm(user=request.user)

    return render(request, 'accounts/profile.html', {'form': form})


# ============================================================
# LANDLORD PAGES â€” role-protected
# ============================================================

@landlord_or_caretaker_required
def landlord_dashboard(request):
    if request.user.is_superuser:
        properties = Property.objects.prefetch_related('units', 'images')
    else:
        properties = Property.objects.filter(
            landlord=request.user,
        ).prefetch_related('units', 'images')
    units = Unit.objects.filter(property__in=properties)
    tenancies = Tenancy.objects.filter(unit__property__in=properties)
    ensure_rent_charges_through_today(tenancies)
    successful_payments = Payment.objects.filter(
        tenancy__unit__property__in=properties,
        status='SUCCESS',
    )
    total_charges = RentCharge.objects.filter(
        tenancy__unit__property__in=properties,
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0')
    total_paid = successful_payments.aggregate(total=Sum('amount'))['total'] or Decimal('0')
    rent_outstanding = max(total_charges - total_paid, Decimal('0'))
    deposit_outstanding = deposit_outstanding_for(tenancies)
    unit_count = units.count()
    occupied_count = units.filter(is_occupied=True).count()
    context = {
        'properties': properties,
        'property_count': properties.count(),
        'unit_count': unit_count,
        'occupied_count': occupied_count,
        'vacant_count': units.filter(is_occupied=False).count(),
        'tenant_count': tenancies.filter(status='ACTIVE').values('tenant').distinct().count(),
        'pending_bookings': Booking.objects.filter(unit__property__in=properties, status='PENDING').count(),
        'pending_maintenance': MaintenanceRequest.objects.filter(tenancy__unit__property__in=properties).exclude(status__in=['RESOLVED', 'CLOSED']).count(),
        'occupancy_rate': round(occupied_count * 100 / unit_count) if unit_count else 0,
        'successful_payments': successful_payments.aggregate(total=Sum('amount'))['total'] or Decimal('0'),
        'unpaid_charges': rent_outstanding,
        'deposit_outstanding': deposit_outstanding,
        'total_outstanding': rent_outstanding + deposit_outstanding,
        'recent_bookings': Booking.objects.filter(
            unit__property__in=properties,
        ).select_related('tenant', 'unit__property').order_by('-created_at')[:5],
        'recent_payments': successful_payments.select_related(
            'tenant', 'tenancy__unit__property',
        ).order_by('-paid_at', '-pk')[:5],
        'recent_maintenance': MaintenanceRequest.objects.filter(
            tenancy__unit__property__in=properties,
        ).select_related('tenancy__tenant', 'tenancy__unit__property').order_by('-created_at')[:5],
        'reviews_awaiting_response': (
            PropertyReview.objects.filter(property__in=properties, is_hidden=False, landlord_response='').count()
            + ServiceReview.objects.filter(
                tenancy__unit__property__in=properties,
                is_hidden=False,
                landlord_response='',
            ).count()
        ),
        'recent_property_reviews': PropertyReview.objects.filter(
            property__in=properties,
            is_hidden=False,
        ).select_related('tenant', 'property').order_by('-created_at')[:5],
        'recent_service_reviews': ServiceReview.objects.filter(
            tenancy__unit__property__in=properties,
            is_hidden=False,
        ).select_related('tenancy__tenant', 'tenancy__unit__property').order_by('-created_at')[:5],
        'monthly_activity': _dashboard_monthly_chart_data(request.user),
    }
    return render(request, 'landlord/dashboard.html', context)


@landlord_or_caretaker_required
def landlord_property_list(request):
    properties = Property.objects.filter(landlord=request.user).prefetch_related('units')
    return render(request, 'landlord/property_list.html', {'properties': properties})


@landlord_or_caretaker_required
def property_create(request):
    if request.method == 'POST':
        form = PropertyForm(request.POST)
        if form.is_valid():
            prop = form.save(commit=False)
            prop.landlord = request.user
            prop.save()
            messages.success(request, 'Property created successfully.')
            return redirect('rentals:landlord_property_detail', property_id=prop.pk)
    else:
        form = PropertyForm()
    return render(request, 'landlord/property_form.html', {'form': form})


@landlord_or_caretaker_required
def property_edit(request, property_id):
    prop = get_object_or_404(Property, pk=property_id, landlord=request.user)
    if request.method == 'POST':
        form = PropertyForm(request.POST, instance=prop)
        if form.is_valid():
            form.save()
            messages.success(request, 'Property updated successfully.')
            return redirect('rentals:landlord_property_detail', property_id=prop.pk)
    else:
        form = PropertyForm(instance=prop)
    return render(request, 'landlord/property_form.html', {'form': form, 'property': prop})


@landlord_or_caretaker_required
def property_delete(request, property_id):
    prop = get_object_or_404(Property, pk=property_id, landlord=request.user)
    if request.method == 'POST':
        if prop.units.filter(tenancies__isnull=False).exists():
            messages.error(request, 'Cannot delete a property with tenancy history. Unpublish it instead to preserve records.')
            return redirect('rentals:landlord_property_detail', property_id=prop.pk)
        prop.delete()
        messages.success(request, 'Property deleted successfully.')
        return redirect('rentals:landlord_property_list')
    return render(request, 'landlord/property_confirm_delete.html', {'property': prop})


@landlord_or_caretaker_required
def landlord_property_detail(request, property_id):
    prop = get_object_or_404(
        Property.objects.prefetch_related('images', 'units').annotate(
            average_rating=Avg('reviews__rating', filter=Q(reviews__is_hidden=False)),
        ),
        pk=property_id,
        landlord=request.user,
    )
    if request.method == 'POST':
        image_form = PropertyImageForm(request.POST, request.FILES)
        if image_form.is_valid():
            image = image_form.save(commit=False)
            image.property = prop
            if image.is_primary or not prop.images.filter(is_primary=True).exists():
                prop.images.update(is_primary=False)
                image.is_primary = True
            image.save()
            messages.success(request, 'Property photo uploaded successfully.')
            return redirect('rentals:landlord_property_detail', property_id=prop.pk)
    else:
        image_form = PropertyImageForm()
    return render(request, 'landlord/property_detail.html', {
        'property': prop,
        'image_form': image_form,
        'average_rating': prop.average_rating,
        'review_count': prop.reviews.filter(is_hidden=False).count(),
        'view_count': prop.view_records.count(),
        'property_reviews': prop.reviews.filter(is_hidden=False).select_related('tenant', 'responded_by'),
        'service_reviews': ServiceReview.objects.filter(
            tenancy__unit__property=prop,
            is_hidden=False,
        ).select_related('tenancy__tenant', 'responded_by'),
    })


@landlord_or_caretaker_required
def unit_create(request, property_id):
    prop = get_object_or_404(Property, pk=property_id, landlord=request.user)
    if request.method == 'POST':
        form = UnitForm(request.POST)
        if form.is_valid():
            unit = form.save(commit=False)
            unit.property = prop
            unit.save()
            messages.success(request, 'Unit added successfully.')
            return redirect('rentals:landlord_property_detail', property_id=prop.pk)
    else:
        form = UnitForm()
    return render(request, 'landlord/unit_form.html', {'form': form, 'property': prop})


@landlord_or_caretaker_required
def unit_edit(request, property_id, unit_id):
    prop = get_object_or_404(Property, pk=property_id, landlord=request.user)
    unit = get_object_or_404(Unit, pk=unit_id, property=prop)
    if request.method == 'POST':
        form = UnitForm(request.POST, instance=unit)
        if form.is_valid():
            form.save()
            messages.success(request, 'Unit updated successfully.')
            return redirect('rentals:landlord_property_detail', property_id=prop.pk)
    else:
        form = UnitForm(instance=unit)
    return render(request, 'landlord/unit_form.html', {'form': form, 'property': prop, 'unit': unit})


@landlord_or_caretaker_required
def tenancy_list(request):
    tenancies = Tenancy.objects.filter(unit__property__landlord=request.user).select_related('tenant', 'unit', 'unit__property')
    return render(request, 'landlord/tenancy_list.html', {'tenancies': tenancies})


@landlord_or_caretaker_required
def tenancy_create(request):
    form = TenancyForm(request.POST or None)
    form.fields['unit'].queryset = Unit.objects.filter(property__landlord=request.user)
    form.fields.pop('status', None)
    if request.method == 'POST' and form.is_valid():
        tenancy = form.save(commit=False)
        tenancy.status = 'ACTIVE' if tenancy.start_date <= timezone.localdate() else 'UPCOMING'
        tenancy.deposit_required = tenancy.unit.deposit_required
        tenancy.deposit_paid = Decimal('0')
        try:
            tenancy.full_clean()
        except Exception as exc:
            form.add_error(None, getattr(exc, 'message_dict', {'__all__': str(exc)}))
        else:
            tenancy.save()
            if tenancy.status == 'ACTIVE':
                ensure_rent_charges_through_today(Tenancy.objects.filter(pk=tenancy.pk))
            tenancy.unit.is_occupied = True
            tenancy.unit.save(update_fields=['is_occupied'])
            notify(tenancy.tenant, 'Tenancy assigned', f'Your tenancy for {tenancy.unit} has been created.', f'/rentals/tenant/dashboard/')
            messages.success(request, 'Tenancy assigned successfully.')
            return redirect('rentals:tenancy_list')
    return render(request, 'landlord/tenancy_form.html', {'form': form})


@landlord_or_caretaker_required
def tenancy_edit(request, tenancy_id):
    tenancy = get_object_or_404(
        Tenancy.objects.select_related('unit', 'unit__property'),
        pk=tenancy_id,
        unit__property__landlord=request.user,
    )
    form = TenancyForm(request.POST or None, instance=tenancy)
    for field_name in ('tenant', 'unit', 'status'):
        form.fields.pop(field_name, None)
    if request.method == 'POST' and form.is_valid():
        updated = form.save(commit=False)
        updated.status = (
            'ENDED' if tenancy.status == 'ENDED'
            else 'UPCOMING' if updated.start_date > timezone.localdate()
            else 'ACTIVE'
        )
        try:
            updated.full_clean()
        except Exception as exc:
            form.add_error(None, getattr(exc, 'message_dict', {'__all__': str(exc)}))
        else:
            updated.save()
            if updated.status == 'ACTIVE':
                ensure_rent_charges_through_today(Tenancy.objects.filter(pk=updated.pk))
            notify(updated.tenant, 'Tenancy updated', f'Your tenancy for {updated.unit} has been updated.')
            messages.success(request, 'Tenancy updated successfully.')
            return redirect('rentals:tenancy_list')
    return render(request, 'landlord/tenancy_form.html', {
        'form': form,
        'page_title': 'Edit Tenancy',
        'submit_label': 'Save changes',
    })


@landlord_or_caretaker_required
def tenancy_delete(request, tenancy_id):
    tenancy = get_object_or_404(
        Tenancy.objects.select_related('unit', 'unit__property'),
        pk=tenancy_id,
        unit__property__landlord=request.user,
    )
    if request.method != 'POST':
        return redirect('rentals:tenancy_list')
    has_history = (
        tenancy.payments.exists()
        or tenancy.charges.exists()
        or tenancy.deposit_transactions.exists()
        or tenancy.maintenance_requests.exists()
        or tenancy.mpesa_transactions.exists()
    )
    if has_history:
        messages.error(request, 'This tenancy has payment, charge, deposit, or service history. End it instead of deleting it.')
        return redirect('rentals:tenancy_list')
    unit = tenancy.unit
    tenancy.delete()
    unit.is_occupied = unit.tenancies.filter(status__in=['ACTIVE', 'UPCOMING']).exists()
    unit.save(update_fields=['is_occupied'])
    messages.success(request, 'Tenancy deleted successfully.')
    return redirect('rentals:tenancy_list')


@landlord_or_caretaker_required
def end_tenancy(request, tenancy_id):
    tenancy = get_object_or_404(Tenancy, pk=tenancy_id, unit__property__landlord=request.user)
    tenancy.end()
    if not tenancy.unit.tenancies.filter(status__in=['ACTIVE', 'UPCOMING']).exists():
        tenancy.unit.is_occupied = False
        tenancy.unit.save(update_fields=['is_occupied'])
    messages.success(request, 'Tenancy ended.')
    return redirect('rentals:tenancy_list')


@tenant_required
def create_booking(request):
    form = BookingForm(request.POST or None)
    form.fields['unit'].queryset = Unit.objects.filter(is_occupied=False)
    if request.method == 'POST' and form.is_valid():
        if form.cleaned_data['unit'].is_occupied:
            form.add_error('unit', 'This unit is already occupied.')
        else:
            booking = form.save(commit=False)
            booking.tenant = request.user
            booking.save()
            notify(booking.unit.property.landlord, 'New booking request', f'{request.user.username} requested a viewing for {booking.unit}.')
            messages.success(request, 'Viewing request submitted.')
            return redirect('rentals:booking_list')
    return render(request, 'bookings/booking_form.html', {'form': form})


@login_required
def booking_list(request):
    role = getattr(getattr(request.user, 'profile', None), 'role', 'TENANT')
    if role in ('LANDLORD', 'CARETAKER') and not request.user.is_superuser:
        bookings = Booking.objects.filter(unit__property__landlord=request.user)
        template = 'landlord/bookings.html'
    else:
        bookings = Booking.objects.filter(tenant=request.user)
        template = 'bookings/booking_list.html'
    return render(request, template, {'bookings': bookings.select_related('tenant', 'unit', 'unit__property')})


@landlord_or_caretaker_required
def approve_booking(request, booking_id):
    booking = get_object_or_404(Booking, pk=booking_id, unit__property__landlord=request.user)
    if booking.unit.is_occupied:
        messages.error(request, 'This unit is already occupied.')
        return redirect('rentals:booking_list')
    booking.status = 'APPROVED'
    booking.responded_at = timezone.now()
    booking.save(update_fields=['status', 'responded_at'])
    notify(booking.tenant, 'Booking approved', f'Your viewing request for {booking.unit} was approved.')
    messages.success(request, 'Booking approved.')
    return redirect('rentals:booking_list')


@landlord_or_caretaker_required
def reject_booking(request, booking_id):
    booking = get_object_or_404(Booking, pk=booking_id, unit__property__landlord=request.user)
    booking.status = 'REJECTED'
    booking.responded_at = timezone.now()
    booking.save(update_fields=['status', 'responded_at'])
    notify(booking.tenant, 'Booking rejected', f'Your viewing request for {booking.unit} was rejected.')
    messages.success(request, 'Booking rejected.')
    return redirect('rentals:booking_list')


@tenant_required
def cancel_booking(request, booking_id):
    booking = get_object_or_404(Booking, pk=booking_id, tenant=request.user)
    booking.status = 'CANCELLED'
    booking.save(update_fields=['status'])
    messages.success(request, 'Booking cancelled.')
    return redirect('rentals:booking_list')


@tenant_required
def tenant_payments(request):
    tenancies = Tenancy.objects.filter(tenant=request.user)
    payments = Payment.objects.filter(tenant=request.user).order_by('-paid_at', '-pk')
    charges = RentCharge.objects.filter(tenancy__tenant=request.user).order_by('-month')
    return render(request, 'payments/payment_history.html', {'tenancies': tenancies, 'payments': payments, 'charges': charges})


@landlord_or_caretaker_required
def landlord_payments(request):
    payments = Payment.objects.filter(tenancy__unit__property__landlord=request.user).select_related('tenant', 'tenancy', 'tenancy__unit')
    return render(request, 'payments/landlord_payments.html', {'payments': payments})


@landlord_or_caretaker_required
def record_payment(request):
    tenancy_queryset = Tenancy.objects.filter(unit__property__landlord=request.user).select_related('unit', 'unit__property')
    tenancy_options = []
    for tenancy_option in tenancy_queryset:
        ensure_rent_charges_through_today(Tenancy.objects.filter(pk=tenancy_option.pk))
        deposit_due = deposit_outstanding_for(Tenancy.objects.filter(pk=tenancy_option.pk))
        total_due = compute_outstanding_balance(tenancy_option)
        tenancy_options.append({
            'tenancy': tenancy_option,
            'deposit_outstanding': deposit_due,
            'rent_outstanding': total_due - deposit_due,
            'outstanding_balance': total_due,
        })
    if request.method == 'POST':
        tenancy = get_object_or_404(Tenancy, pk=request.POST.get('tenancy'), unit__property__landlord=request.user)
        try:
            amount = Decimal(request.POST.get('amount', '0'))
        except (InvalidOperation, TypeError, ValueError):
            amount = Decimal('0')
        method = request.POST.get('method', 'CASH')
        reference = request.POST.get('reference', '').strip()
        outstanding = compute_outstanding_balance(tenancy)
        if not amount.is_finite() or amount <= 0:
            messages.error(request, 'Payment amount must be greater than zero.')
        elif amount > outstanding:
            messages.error(request, 'Payment cannot exceed the outstanding balance.')
        elif not reference:
            messages.error(request, 'A payment reference is required.')
        elif Payment.objects.filter(reference=reference).exists():
            messages.error(request, 'That payment reference has already been used.')
        else:
            record_successful_payment(tenancy, amount, method, reference, request.user)
            notify(tenancy.tenant, 'Payment recorded', f'A payment of KSh {amount} was recorded.')
            messages.success(request, 'Payment recorded successfully.')
            return redirect('rentals:landlord_payments')
    return render(request, 'payments/record_payment.html', {'tenancies': tenancy_options})


def compute_outstanding_balance(tenancy):
    ensure_rent_charges_through_today(Tenancy.objects.filter(pk=tenancy.pk))
    charges = sum((charge.amount for charge in tenancy.charges.all()), Decimal('0'))
    payments = tenancy.payments.filter(status='SUCCESS').aggregate(total=Sum('amount'))['total'] or Decimal('0')
    rent_outstanding = max(charges - payments, Decimal('0'))
    deposit_outstanding = deposit_outstanding_for(Tenancy.objects.filter(pk=tenancy.pk))
    return rent_outstanding + deposit_outstanding


def record_successful_payment(tenancy, amount, method, reference, recorded_by):
    if not amount.is_finite() or amount <= 0 or amount > compute_outstanding_balance(tenancy):
        raise ValueError('Payment amount is outside the outstanding balance.')
    with db_transaction.atomic():
        remaining = amount
        deposit_due = deposit_outstanding_for(Tenancy.objects.filter(pk=tenancy.pk))
        deposit_allocation = min(remaining, deposit_due)
        if deposit_allocation > 0:
            DepositTransaction.objects.create(
                tenancy=tenancy,
                transaction_type='RECEIVED',
                amount=deposit_allocation,
                reason=f'{method} deposit payment ({reference})',
                created_by=recorded_by,
            )
            remaining -= deposit_allocation
        created_payments = []
        unpaid = tenancy.charges.filter(is_paid=False).order_by('due_date', 'month')
        for charge in unpaid:
            paid = tenancy.payments.filter(status='SUCCESS', rent_charge=charge).aggregate(total=Sum('amount'))['total'] or Decimal('0')
            charge_remaining = charge.amount - paid
            if charge_remaining <= 0:
                charge.is_paid = True
                charge.save(update_fields=['is_paid'])
                continue
            allocation = min(remaining, charge_remaining)
            if allocation > 0:
                if Payment.objects.filter(reference=reference).exists():
                    payment_reference = f"{reference}-{uuid.uuid4().hex[:8]}"
                else:
                    payment_reference = reference
                payment = Payment.objects.create(
                    tenant=tenancy.tenant,
                    tenancy=tenancy,
                    rent_charge=charge,
                    amount=allocation,
                    method=method,
                    reference=payment_reference,
                    status='SUCCESS',
                    paid_at=timezone.now(),
                    recorded_by=recorded_by,
                )
                created_payments.append(payment)
                remaining -= allocation
            new_paid = paid + allocation
            if new_paid >= charge.amount:
                charge.is_paid = True
                charge.save(update_fields=['is_paid'])
            if remaining <= 0:
                break
        if remaining > 0:
            raise ValueError('The payment exceeds currently available rent and deposit balances.')
        return created_payments


@landlord_or_caretaker_required
@require_POST
def generate_monthly_charges(request):
    today = timezone.localdate()
    month = today.replace(day=1)
    created = 0
    tenancies = Tenancy.objects.filter(status='ACTIVE')
    if not request.user.is_superuser:
        tenancies = tenancies.filter(unit__property__landlord=request.user)
    for tenancy in tenancies:
        charge, was_created = RentCharge.objects.get_or_create(
            tenancy=tenancy,
            month=month,
            defaults={
                'amount': tenancy.monthly_rent,
                'due_date': month,
            },
        )
        created += 1 if was_created else 0
    messages.success(request, f'Generated {created} rent charge(s).')
    return redirect('rentals:landlord_dashboard')


@tenant_required
def tenant_statement(request, tenancy_id):
    tenancy = get_object_or_404(Tenancy, pk=tenancy_id, tenant=request.user)
    return render(request, 'payments/statement.html', {
        'tenancy': tenancy,
        'charges': tenancy.charges.all(),
        'payments': tenancy.payments.filter(status='SUCCESS'),
        'deposits': tenancy.deposit_transactions.all(),
        'outstanding': compute_outstanding_balance(tenancy) + deposit_outstanding_for(Tenancy.objects.filter(pk=tenancy.pk)),
    })


@landlord_or_caretaker_required
def deposit_list(request):
    tenancies = Tenancy.objects.filter(unit__property__landlord=request.user)
    ledger = DepositTransaction.objects.filter(tenancy__unit__property__landlord=request.user)
    return render(request, 'landlord/deposit_ledger.html', {'tenancies': tenancies, 'ledger': ledger})


@landlord_or_caretaker_required
def add_deposit_deduction(request, tenancy_id):
    tenancy = get_object_or_404(Tenancy, pk=tenancy_id, unit__property__landlord=request.user)
    balance = deposit_balance(tenancy)
    form = DepositDeductionForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        deduction = form.save(commit=False)
        if deduction.amount <= 0:
            form.add_error('amount', 'Deduction must be greater than zero.')
        elif deduction.amount > balance:
            form.add_error('amount', 'Deduction cannot exceed the deposit balance.')
        else:
            deduction.tenancy = tenancy
            deduction.transaction_type = 'DEDUCTION'
            deduction.created_by = request.user
            deduction.save()
            notify(tenancy.tenant, 'Deposit deduction', f'A deposit deduction of KSh {deduction.amount} was recorded: {deduction.reason}')
            messages.success(request, 'Deposit deduction recorded.')
            return redirect('rentals:deposit_list')
    return render(request, 'landlord/clearance_form.html', {'form': form, 'tenancy': tenancy, 'balance': balance})


def deposit_balance(tenancy):
    received = tenancy.deposit_transactions.filter(transaction_type='RECEIVED').aggregate(total=Sum('amount'))['total'] or Decimal('0')
    received += tenancy.deposit_paid
    deductions = tenancy.deposit_transactions.filter(transaction_type='DEDUCTION').aggregate(total=Sum('amount'))['total'] or Decimal('0')
    refunds = tenancy.deposit_transactions.filter(transaction_type='REFUND').aggregate(total=Sum('amount'))['total'] or Decimal('0')
    return received - deductions - refunds


@tenant_required
def create_maintenance(request):
    form = MaintenanceForm(
        request.POST or None,
        initial={'service_provider': request.GET.get('provider', '')},
    )
    tenancies = Tenancy.objects.filter(tenant=request.user, status='ACTIVE')
    landlord_ids = tenancies.values_list('unit__property__landlord_id', flat=True)
    form.fields['service_provider'].queryset = ServiceProvider.objects.filter(
        landlord_id__in=landlord_ids,
        email__gt='',
    )
    if request.method == 'POST' and form.is_valid():
        tenancy_id = request.POST.get('tenancy')
        tenancy = get_object_or_404(Tenancy, pk=tenancy_id, tenant=request.user, status='ACTIVE')
        maintenance = form.save(commit=False)
        if (
            maintenance.service_provider
            and maintenance.service_provider.landlord_id != tenancy.unit.property.landlord_id
        ):
            form.add_error('service_provider', 'Choose a provider listed by your landlord.')
            return render(request, 'maintenance/report_form.html', {'form': form, 'tenancies': tenancies})
        maintenance.tenancy = tenancy
        maintenance.save()
        landlord = tenancy.unit.property.landlord
        notify(
            landlord,
            'New service request' if maintenance.service_provider else 'Maintenance request',
            f'{request.user.username} reported: {maintenance.description}',
        )
        notify(request.user, 'Service request submitted', f'Your request for {maintenance.category} was submitted.')
        if maintenance.service_provider:
            notify_service_provider(
                maintenance,
                f'Service request: {maintenance.category}',
                (
                    f'{request.user.get_full_name() or request.user.username} requested {maintenance.category} '
                    f'at {tenancy.unit.property.name}, unit {tenancy.unit.unit_number}.\n\n'
                    f'{maintenance.description}\n\n'
                    f'Tenant contact: {request.user.profile.phone or "Not provided"} '
                    f'({request.user.email})'
                ),
            )
        messages.success(request, 'Maintenance request submitted.')
        return redirect('rentals:maintenance_list')
    return render(request, 'maintenance/report_form.html', {'form': form, 'tenancies': tenancies})


@login_required
def maintenance_list(request):
    role = getattr(getattr(request.user, 'profile', None), 'role', 'TENANT')
    if role in ('LANDLORD', 'CARETAKER') and not request.user.is_superuser:
        requests = MaintenanceRequest.objects.filter(tenancy__unit__property__landlord=request.user)
        template = 'maintenance/maintenance_list.html'
    else:
        requests = MaintenanceRequest.objects.filter(tenancy__tenant=request.user)
        template = 'maintenance/maintenance_list.html'
    return render(request, template, {'maintenance_requests': requests.select_related('tenancy', 'tenancy__unit')})


@landlord_or_caretaker_required
def maintenance_detail(request, maintenance_id):
    maintenance = get_object_or_404(MaintenanceRequest, pk=maintenance_id, tenancy__unit__property__landlord=request.user)
    if request.method == 'POST':
        status = request.POST.get('status')
        if status in dict(MaintenanceRequest.STATUS_CHOICES):
            maintenance.status = status
        maintenance.resolution_notes = request.POST.get('resolution_notes', maintenance.resolution_notes)
        maintenance.save()
        notify(maintenance.tenancy.tenant, 'Maintenance update', f'Your maintenance request is now {maintenance.get_status_display()}.')
        notify_service_provider(
            maintenance,
            f'Service request update: {maintenance.get_status_display()}',
            f'The service request for {maintenance.category} at {maintenance.tenancy.unit} is now {maintenance.get_status_display()}.',
        )
        messages.success(request, 'Maintenance request updated.')
    providers = ServiceProvider.objects.filter(landlord=request.user)
    return render(request, 'maintenance/detail.html', {'maintenance': maintenance, 'providers': providers})


@landlord_or_caretaker_required
def provider_list(request):
    providers = ServiceProvider.objects.filter(landlord=request.user)
    editing_provider = None
    if request.GET.get('edit'):
        editing_provider = get_object_or_404(providers, pk=request.GET['edit'])
    form = ServiceProviderForm(
        request.POST or None,
        instance=editing_provider,
    )
    if request.method == 'POST' and form.is_valid():
        provider = form.save(commit=False)
        if not provider.pk:
            provider.landlord = request.user
        provider.save()
        messages.success(request, 'Service provider updated.' if editing_provider else 'Service provider added.')
        return redirect('rentals:provider_list')
    return render(request, 'maintenance/providers.html', {
        'providers': providers,
        'form': form,
        'editing_provider': editing_provider,
    })


@tenant_required
def tenant_provider_list(request):
    landlord_ids = Tenancy.objects.filter(
        tenant=request.user,
        status='ACTIVE',
    ).values('unit__property__landlord_id')
    providers = ServiceProvider.objects.filter(
        landlord_id__in=landlord_ids,
        email__gt='',
    )
    return render(request, 'maintenance/tenant_providers.html', {'providers': providers})


@login_required
def notification_list(request):
    notifications = Notification.objects.filter(user=request.user)
    return render(request, 'notifications/list.html', {'notifications': notifications})


@login_required
def notification_mark_read(request, notification_id):
    notification = get_object_or_404(Notification, pk=notification_id, user=request.user)
    notification.is_read = True
    notification.save(update_fields=['is_read'])
    if notification.link:
        return redirect(notification.link)
    return redirect('rentals:notification_list')


@tenant_required
def initiate_mpesa_payment(request):
    tenant_options = []
    tenancies = Tenancy.objects.filter(
        tenant=request.user,
    ).select_related('unit', 'unit__property').order_by(
        'unit__property__name', 'unit__unit_number',
    )
    for tenancy_option in tenancies:
        ensure_rent_charges_through_today(Tenancy.objects.filter(pk=tenancy_option.pk))
        rent_balance = max(
            sum((charge.amount for charge in tenancy_option.charges.all()), Decimal('0'))
            - (tenancy_option.payments.filter(status='SUCCESS').aggregate(total=Sum('amount'))['total'] or Decimal('0')),
            Decimal('0'),
        )
        deposit_balance = deposit_outstanding_for(Tenancy.objects.filter(pk=tenancy_option.pk))
        balance = rent_balance + deposit_balance
        if balance > 0:
            tenant_options.append({
                'tenancy': tenancy_option,
                'outstanding_balance': balance,
                'rent_outstanding': rent_balance,
                'deposit_outstanding': deposit_balance,
            })
    context = {'tenancies': tenant_options}

    if request.method == 'POST':
        tenancy = get_object_or_404(Tenancy, pk=request.POST.get('tenancy'), tenant=request.user)
        try:
            amount = Decimal(request.POST.get('amount', '0'))
        except (InvalidOperation, TypeError, ValueError):
            amount = Decimal('0')
        phone = request.POST.get('phone', '').strip()
        outstanding_balance = compute_outstanding_balance(tenancy)
        if (
            not amount.is_finite()
            or amount <= 0
            or amount != amount.to_integral_value()
            or amount > outstanding_balance
            or outstanding_balance <= 0
        ):
            messages.error(request, 'Enter a whole-shilling amount above zero and not above the outstanding balance.')
            return render(request, 'payments/mpesa_initiate.html', context)
        try:
            from .mpesa import get_callback_url, normalize_phone, stk_push
            phone = normalize_phone(phone)
            callback_url = get_callback_url(request, '/rentals/payments/mpesa/callback/')
            response = stk_push(phone, amount, f'TENANCY-{tenancy.pk}', callback_url)
            checkout_id = response['CheckoutRequestID']
            transaction = MpesaTransaction.objects.create(
                checkout_request_id=checkout_id,
                merchant_request_id=response.get('MerchantRequestID', ''),
                tenancy=tenancy,
                phone=phone,
                amount=amount,
                raw_callback=response,
            )
            request.session[f'mpesa_tenancy_{checkout_id}'] = tenancy.pk
            messages.success(request, 'STK Push sent. Complete the payment on your phone.')
            return redirect('rentals:tenant_payments')
        except Exception as exc:
            messages.error(request, f'M-Pesa request failed: {exc}')
    return render(request, 'payments/mpesa_initiate.html', context)


@csrf_exempt
@db_transaction.atomic
def mpesa_callback(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    import json
    try:
        payload = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    print("MPESA CALLBACK RECEIVED:", payload)

    body = payload.get('Body', {}).get('stkCallback', {})
    checkout_id = body.get('CheckoutRequestID')
    if not checkout_id:
        return JsonResponse({'error': 'Missing checkout request ID'}, status=400)

    transaction = MpesaTransaction.objects.select_for_update().filter(checkout_request_id=checkout_id).first()
    if not transaction:
        print("MPESA CALLBACK: Unknown checkout_id", checkout_id)
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Unknown transaction'})
    if transaction.status != 'PENDING':
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Already processed'})

    transaction.raw_callback = payload
    if body.get('ResultCode') != 0:
        print("MPESA CALLBACK FAILED:", body.get('ResultCode'), body.get('ResultDesc'))
        transaction.status = 'FAILED'
        transaction.completed_at = timezone.now()
        transaction.save(update_fields=['raw_callback', 'status', 'completed_at'])
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})

    metadata = body.get('CallbackMetadata', {}).get('Item', [])
    values = {item['Name']: item.get('Value') for item in metadata if 'Name' in item and 'Value' in item}

    is_sandbox = getattr(settings, 'MPESA_ENVIRONMENT', 'sandbox').strip().lower() == 'sandbox'
    if 'Amount' in values and not is_sandbox:
        try:
            callback_amount = Decimal(str(values['Amount']))
        except (InvalidOperation, TypeError, ValueError):
            callback_amount = None
        if callback_amount != transaction.amount:
            print("MPESA AMOUNT MISMATCH:", callback_amount, transaction.amount)
            transaction.status = 'FAILED'
            transaction.completed_at = timezone.now()
            transaction.save(update_fields=['raw_callback', 'status', 'completed_at'])
            return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})

    receipt = str(values.get('MpesaReceiptNumber', ''))
    phone = str(values.get('PhoneNumber', transaction.phone))
    if not transaction.tenancy:
        transaction.status = 'FAILED'
        transaction.completed_at = timezone.now()
        transaction.save(update_fields=['raw_callback', 'status', 'completed_at'])
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})

    try:
        with db_transaction.atomic():
            allocations = record_successful_payment(
                transaction.tenancy,
                transaction.amount,
                'MPESA',
                receipt or checkout_id,
                transaction.tenancy.tenant,
            )
            transaction.payment = allocations[0] if allocations else None
            transaction.mpesa_receipt_number = receipt
            transaction.phone = phone
            transaction.status = 'SUCCESS'
            transaction.completed_at = timezone.now()
            transaction.save(update_fields=[
                'payment', 'mpesa_receipt_number', 'phone', 'status',
                'completed_at', 'raw_callback',
            ])
            print("MPESA PAYMENT RECORDED SUCCESSFULLY:", receipt)
    except Exception as exc:
        print("MPESA RECORDING ERROR:", repr(exc))
        transaction.status = 'FAILED'
        transaction.completed_at = timezone.now()
        transaction.save(update_fields=['raw_callback', 'status', 'completed_at'])
        return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})

    notify(transaction.tenancy.tenant, 'Payment successful', f'M-Pesa payment of KSh {transaction.amount} was confirmed.')
    return JsonResponse({'ResultCode': 0, 'ResultDesc': 'Accepted'})


@login_required
def mpesa_status(request, checkout_id):
    transaction = get_object_or_404(MpesaTransaction, checkout_request_id=checkout_id)
    if transaction.payment and transaction.payment.tenant != request.user:
        raise Http404
    return JsonResponse({'status': transaction.status, 'receipt': transaction.mpesa_receipt_number})


# ============================================================
# TENANT PAGES â€” role-protected
# ============================================================

@tenant_required
def tenant_dashboard(request):
    tenancies = Tenancy.objects.filter(tenant=request.user).select_related(
        'unit', 'unit__property',
    ).prefetch_related('unit__property__images').order_by('-start_date')
    bookings = Booking.objects.filter(tenant=request.user).select_related(
        'unit', 'unit__property',
    ).order_by('-created_at')[:5]
    payments = Payment.objects.filter(tenant=request.user).select_related(
        'tenancy', 'rent_charge',
    ).order_by('-paid_at', '-pk')[:5]
    charges = RentCharge.objects.filter(tenancy__tenant=request.user)
    ensure_rent_charges_through_today(tenancies)
    maintenance_requests = MaintenanceRequest.objects.filter(
        tenancy__tenant=request.user,
    ).select_related('tenancy__unit', 'tenancy__unit__property').order_by(
        '-created_at',
    )[:5]
    total_charges = charges.aggregate(total=Sum('amount'))['total'] or Decimal('0')
    total_paid = Payment.objects.filter(
        tenant=request.user, status='SUCCESS',
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0')
    rent_outstanding = max(total_charges - total_paid, Decimal('0'))
    deposit_outstanding = deposit_outstanding_for(tenancies)
    outstanding_balance = rent_outstanding + deposit_outstanding
    payment_total = total_paid + outstanding_balance
    current_tenancy = tenancies.filter(status='ACTIVE').order_by('-start_date').first()
    next_payment = charges.filter(is_paid=False).order_by('due_date').values_list(
        'due_date',
        flat=True,
    ).first()
    property_reviews = PropertyReview.objects.filter(
        tenancy__tenant=request.user,
    ).select_related('property', 'tenancy__unit').order_by('-updated_at')
    service_reviews = ServiceReview.objects.filter(
        tenancy__tenant=request.user,
    ).select_related('tenancy__unit__property').order_by('-updated_at')

    return render(request, 'tenant/dashboard.html', {
        'tenancies': tenancies,
        'current_tenancy': current_tenancy,
        'next_payment': next_payment,
        'active_tenancies': tenancies.filter(status='ACTIVE').count(),
        'pending_bookings': Booking.objects.filter(
            tenant=request.user, status='PENDING',
        ).count(),
        'outstanding_balance': outstanding_balance,
        'rent_outstanding_balance': rent_outstanding,
        'deposit_outstanding_balance': deposit_outstanding,
        'paid_percentage': round(total_paid * 100 / payment_total) if payment_total else 0,
        'total_paid': total_paid,
        'open_maintenance': MaintenanceRequest.objects.filter(
            tenancy__tenant=request.user,
        ).exclude(status__in=['RESOLVED', 'CLOSED']).count(),
        'bookings': bookings,
        'payments': payments,
        'maintenance_requests': maintenance_requests,
        'property_reviews': property_reviews,
        'service_reviews': service_reviews,
        'monthly_activity': _dashboard_monthly_chart_data(request.user),
    })


# ============================================================
# BOOKINGS & PAYMENTS
# ============================================================

