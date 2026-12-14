import logging
import secrets
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib.auth.models import User
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from requests.exceptions import RequestException
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from django.db import transaction as db_transaction
from rentals.mpesa import MpesaAPIError, get_callback_url, normalize_phone, stk_push, stk_query

from rentals.models import (
    Booking, DepositTransaction, MaintenanceRequest, MpesaTransaction,
    Notification, Payment, Property, PropertyImage, PropertyReview, RentCharge,
    ServiceProvider, Tenancy, Unit,
    ServiceReview,
)
from rentals.accounting import deposit_outstanding_for, ensure_rent_charges_through_today
from rentals.views import compute_outstanding_balance, record_successful_payment
from rentals.mpesa import MpesaAPIError, get_callback_url, normalize_phone, stk_push
from rentals.notification_utils import notify, notify_service_provider
from rentals.rent_reminders import send_month_end_rent_reminders
from .media import uploaded_image_response
from .serializers import (
    BookingSerializer, MaintenanceSerializer, PaymentSerializer,
    PropertyImageSerializer, PropertySerializer, ServiceProviderSerializer,
    TenancySerializer, UnitSerializer,
)

logger = logging.getLogger(__name__)


def user_role(user):
    if user.is_staff or user.is_superuser:
        return 'ADMIN'
    return getattr(getattr(user, 'profile', None), 'role', 'TENANT')


def can_manage(user):
    return user.is_staff or user_role(user) in ('LANDLORD', 'CARETAKER')


def _review_model(kind):
    if kind == 'property':
        return PropertyReview
    if kind == 'service':
        return ServiceReview
    raise ValidationError({'kind': 'Choose property or service.'})


def _review_payload(review, kind):
    prop = review.property if kind == 'property' else review.tenancy.unit.property
    tenant = review.tenant if kind == 'property' else review.tenancy.tenant
    return {
        'id': review.pk,
        'kind': kind,
        'tenancy': review.tenancy_id,
        'property': prop.pk,
        'property_name': prop.name,
        'tenant_name': tenant.get_full_name() or tenant.username,
        'tenant_id': tenant.pk,
        'rating': review.rating,
        'review': review.review,
        'response': review.landlord_response,
        'created_at': review.created_at,
        'is_reported': review.is_reported,
        'is_hidden': review.is_hidden,
    }


def _save_tenancy_review(tenancy, tenant, kind, data):
    if kind not in ('property', 'service'):
        raise ValidationError({'kind': 'Choose property or service.'})
    try:
        rating = int(data.get('rating'))
    except (TypeError, ValueError) as exc:
        raise ValidationError({'rating': 'Choose a rating from 1 to 5.'}) from exc
    if rating not in range(1, 6):
        raise ValidationError({'rating': 'Choose a rating from 1 to 5.'})
    comment = str(data.get('review', '')).strip()
    if kind == 'property':
        review, _ = PropertyReview.objects.update_or_create(
            tenancy=tenancy,
            defaults={
                'property': tenancy.unit.property,
                'tenant': tenant,
                'rating': rating,
                'review': comment,
            },
        )
    else:
        review, _ = ServiceReview.objects.update_or_create(
            tenancy=tenancy,
            defaults={'rating': rating, 'review': comment},
        )
    return review


@api_view(['GET', 'POST'])
@permission_classes([permissions.IsAuthenticated])
def reviews_center(request):
    user = request.user
    role = user_role(user)
    if request.method == 'GET':
        if role == 'TENANT':
            tenancies = Tenancy.objects.filter(tenant=user).select_related(
                'unit__property', 'property_review', 'service_review',
            ).order_by('-start_date')
            results = []
            for tenancy in tenancies:
                try:
                    property_review = _review_payload(tenancy.property_review, 'property')
                except PropertyReview.DoesNotExist:
                    property_review = None
                try:
                    service_review = _review_payload(tenancy.service_review, 'service')
                except ServiceReview.DoesNotExist:
                    service_review = None
                results.append({
                    'id': tenancy.pk,
                    'property': tenancy.unit.property_id,
                    'property_name': tenancy.unit.property.name,
                    'unit_label': str(tenancy.unit),
                    'status': tenancy.status,
                    'property_review': property_review,
                    'service_review': service_review,
                })
            return Response({'tenancies': results})

        if role not in ('LANDLORD', 'ADMIN'):
            raise PermissionDenied('You do not have permission to view reviews.')
        property_reviews = PropertyReview.objects.select_related('property', 'tenant', 'tenancy')
        service_reviews = ServiceReview.objects.select_related('tenancy__unit__property', 'tenancy__tenant')
        if role == 'ADMIN':
            property_reviews = property_reviews.filter(is_reported=True)
            service_reviews = service_reviews.filter(is_reported=True)
        if not user.is_staff:
            property_reviews = property_reviews.filter(property__landlord=user)
            service_reviews = service_reviews.filter(tenancy__unit__property__landlord=user)
        payload = [_review_payload(item, 'property') for item in property_reviews]
        payload += [_review_payload(item, 'service') for item in service_reviews]
        return Response({'reviews': payload})

    action_name = str(request.data.get('action', 'submit')).lower()
    kind = str(request.data.get('kind', '')).lower()
    model = _review_model(kind)
    if action_name == 'submit':
        if role != 'TENANT':
            raise PermissionDenied('Only tenants can submit reviews.')
        tenancy = get_object_or_404(
            Tenancy.objects.select_related('unit__property'),
            pk=request.data.get('tenancy'),
            tenant=user,
        )
        review = _save_tenancy_review(tenancy, user, kind, request.data)
        return Response(_review_payload(review, kind))

    review = get_object_or_404(model, pk=request.data.get('review_id'))
    prop = review.property if kind == 'property' else review.tenancy.unit.property
    if action_name == 'report':
        tenant = review.tenant if kind == 'property' else review.tenancy.tenant
        if tenant.pk == user.pk:
            raise ValidationError({'detail': 'You cannot report your own review.'})
        review.is_reported = True
        review.save(update_fields=['is_reported'])
    elif action_name == 'reply':
        landlord_owns_property = role == 'LANDLORD' and prop.landlord_id == user.id
        if not user.is_staff and not landlord_owns_property:
            raise PermissionDenied('You can only reply to reviews for your properties.')
        response_text = str(request.data.get('response', '')).strip()
        if not response_text:
            raise ValidationError({'response': 'Enter a response before saving.'})
        review.landlord_response = response_text
        review.responded_by = user
        review.save(update_fields=['landlord_response', 'responded_by', 'updated_at'])
    elif action_name == 'moderate':
        if not user.is_staff:
            raise PermissionDenied('Only staff can moderate reviews.')
        if not review.is_reported:
            raise ValidationError({'detail': 'Only reported reviews can be moderated.'})
        review.is_hidden = bool(request.data.get('is_hidden'))
        review.save(update_fields=['is_hidden'])
    else:
        raise ValidationError({'action': 'Unsupported review action.'})
    return Response(_review_payload(review, kind))


@api_view(['GET'])
@permission_classes([permissions.AllowAny])
def month_end_rent_reminders(request):
    secret = settings.RENT_REMINDER_CRON_SECRET
    supplied = request.headers.get('Authorization', '')
    if not secret:
        return Response({'detail': 'Rent reminder scheduler is not configured.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if not secrets.compare_digest(supplied, f'Bearer {secret}'):
        return Response({'detail': 'Unauthorized.'}, status=status.HTTP_401_UNAUTHORIZED)
    result = send_month_end_rent_reminders()
    return Response(result)


def dashboard_activity(user):
    if user.is_staff:
        bookings = Booking.objects.all()
        payments = Payment.objects.filter(paid_at__isnull=False).order_by('-paid_at')
        maintenance = MaintenanceRequest.objects.all()
        manager_view = True
    elif can_manage(user):
        bookings = Booking.objects.filter(unit__property__landlord=user)
        payments = Payment.objects.filter(
            tenancy__unit__property__landlord=user,
            paid_at__isnull=False,
        ).order_by('-paid_at')
        maintenance = MaintenanceRequest.objects.filter(
            tenancy__unit__property__landlord=user,
        )
        manager_view = True
    else:
        bookings = Booking.objects.filter(tenant=user)
        payments = Payment.objects.filter(
            tenant=user, paid_at__isnull=False,
        ).order_by('-paid_at')
        maintenance = MaintenanceRequest.objects.filter(tenancy__tenant=user)
        manager_view = False

    activity = []
    for booking in     bookings.select_related('tenant', 'unit').order_by('-created_at')[:5]:
        activity.append({
            'id': booking.pk,
            'kind': 'booking',
            'icon': '▦',
            'title': 'Viewing request',
            'detail': f'{booking.unit} · {booking.tenant.get_full_name() or booking.tenant.username}' if manager_view else f'{booking.unit} · {booking.get_status_display()}',
            '_timestamp': booking.created_at,
        })
    for payment in payments.select_related('tenant', 'tenancy__unit')[:5]:
        activity.append({
            'id': payment.pk,
            'kind': 'payment',
            'icon': '▣',
            'title': 'Payment received' if manager_view else 'Payment recorded',
            'detail': f'KSh {payment.amount} · {payment.tenancy.unit}',
            '_timestamp': payment.paid_at,
        })
    for item in maintenance.select_related(
        'tenancy__tenant', 'tenancy__unit',
    ).order_by('-created_at')[:5]:
        activity.append({
            'id': item.pk,
            'kind': 'maintenance',
            'icon': '⚒',
            'title': 'Maintenance request',
            'detail': f'{item.category} · {item.tenancy.unit}',
            '_timestamp': item.created_at,
        })

    activity.sort(key=lambda item: item['_timestamp'], reverse=True)
    recent = activity[:5]
    for item in recent:
        item['created_at'] = item.pop('_timestamp').isoformat()
    return recent


def dashboard_monthly_activity(user):
    if user.is_staff or user.is_superuser:
        bookings = Booking.objects.all()
        payments = Payment.objects.filter(status='SUCCESS')
        charges = RentCharge.objects.all()
    elif can_manage(user):
        bookings = Booking.objects.filter(unit__property__landlord=user)
        payments = Payment.objects.filter(
            tenancy__unit__property__landlord=user,
            status='SUCCESS',
        )
        charges = RentCharge.objects.filter(tenancy__unit__property__landlord=user)
    else:
        bookings = Booking.objects.filter(tenant=user)
        payments = Payment.objects.filter(tenant=user, status='SUCCESS')
        charges = RentCharge.objects.filter(tenancy__tenant=user)

    today = timezone.localdate()
    current_month = today.year * 12 + today.month - 1
    months = []
    for offset in range(5, -1, -1):
        year, month_index = divmod(current_month - offset, 12)
        month = month_index + 1
        months.append({
            'key': f'{year:04d}-{month:02d}',
            'label': date(year, month, 1).strftime('%b'),
        })

    first_year, first_month_number = (int(value) for value in months[0]['key'].split('-'))
    last_year, last_month_index = divmod(current_month + 1, 12)
    range_start = date(first_year, first_month_number, 1)
    range_end = date(last_year, last_month_index + 1, 1)

    booking_counts = bookings.filter(
        created_at__date__gte=range_start,
        created_at__date__lt=range_end,
    ).annotate(period=TruncMonth('created_at')).values('period').annotate(
        total=Count('pk'),
    )
    payment_totals = payments.filter(
        paid_at__date__gte=range_start,
        paid_at__date__lt=range_end,
        paid_at__isnull=False,
    ).annotate(period=TruncMonth('paid_at')).values('period').annotate(
        amount=Sum('amount'),
        count=Count('pk'),
    )
    charge_totals = charges.filter(
        due_date__gte=range_start,
        due_date__lt=range_end,
    ).annotate(period=TruncMonth('due_date')).values('period').annotate(
        amount=Sum('amount'),
    )

    results = {
        item['key']: {
            'month': item['label'],
            'payments': Decimal('0'),
            'payment_count': 0,
            'charges': Decimal('0'),
            'bookings': 0,
        }
        for item in months
    }
    for item in booking_counts:
        results[item['period'].strftime('%Y-%m')]['bookings'] = item['total']
    for item in payment_totals:
        result = results[item['period'].strftime('%Y-%m')]
        result['payments'] = item['amount'] or Decimal('0')
        result['payment_count'] = item['count']
    for item in charge_totals:
        results[item['period'].strftime('%Y-%m')]['charges'] = item['amount'] or Decimal('0')
    return list(results.values())


class PropertyViewSet(viewsets.ModelViewSet):
    serializer_class = PropertySerializer

    def get_permissions(self):
        if self.action in ('list', 'retrieve') or (
            self.action == 'reviews' and self.request.method == 'GET'
        ):
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = Property.objects.select_related('landlord').prefetch_related('units', 'images')
        user = self.request.user
        if user.is_authenticated and (user.is_staff or user_role(user) in ('LANDLORD', 'CARETAKER')):
            if self.action == 'list' and self.request.query_params.get('mine') == 'true' and not user.is_staff:
                return queryset.filter(landlord=user)
            if user.is_staff:
                return queryset
            return queryset.filter(Q(is_published=True) | Q(landlord=user)).distinct()
        return queryset.filter(is_published=True)

    def perform_create(self, serializer):
        if not can_manage(self.request.user):
            raise PermissionDenied('Only landlords can create properties.')
        serializer.save(landlord=self.request.user)

    def perform_update(self, serializer):
        prop = self.get_object()
        if not self.request.user.is_staff and prop.landlord_id != self.request.user.id:
            raise PermissionDenied('You can only manage your own properties.')
        serializer.save()

    def perform_destroy(self, instance):
        if not self.request.user.is_staff and instance.landlord_id != self.request.user.id:
            raise PermissionDenied('You can only manage your own properties.')
        if instance.units.filter(tenancies__isnull=False).exists():
            raise ValidationError('Cannot delete a property with tenancy history. Unpublish it instead to preserve financial records.')
        instance.delete()

    @action(detail=True, methods=['get', 'post'], url_path='reviews')
    def reviews(self, request, pk=None):
        prop = self.get_object()
        if request.method == 'GET':
            property_reviews = PropertyReview.objects.filter(
                property=prop,
                is_hidden=False,
            ).select_related('tenant', 'tenancy', 'responded_by')
            service_reviews = ServiceReview.objects.filter(
                tenancy__unit__property=prop,
                is_hidden=False,
            ).select_related('tenancy__tenant', 'responded_by')
            tenancies = []
            if request.user.is_authenticated and user_role(request.user) == 'TENANT':
                tenancies = list(Tenancy.objects.filter(
                    tenant=request.user,
                    unit__property=prop,
                ).select_related(
                    'unit__property', 'property_review', 'service_review',
                ).order_by('-start_date'))
            return Response({
                'average_rating': property_reviews.aggregate(value=Avg('rating'))['value'],
                'review_count': property_reviews.count(),
                'service_average_rating': service_reviews.aggregate(value=Avg('rating'))['value'],
                'service_review_count': service_reviews.count(),
                'view_count': prop.view_records.count(),
                'tenancies': [{
                    'id': tenancy.pk,
                    'unit_label': str(tenancy.unit),
                    'status': tenancy.status,
                    'property_review': _review_payload(tenancy.property_review, 'property') if hasattr(tenancy, 'property_review') else None,
                    'service_review': _review_payload(tenancy.service_review, 'service') if hasattr(tenancy, 'service_review') else None,
                } for tenancy in tenancies],
                'property_reviews': [_review_payload(item, 'property') for item in property_reviews],
                'service_reviews': [_review_payload(item, 'service') for item in service_reviews],
            })

        if user_role(request.user) != 'TENANT':
            raise PermissionDenied('Only tenants can submit property and service reviews.')
        tenancy = get_object_or_404(
            Tenancy,
            pk=request.data.get('tenancy'),
            tenant=request.user,
            unit__property=prop,
        )
        kind = str(request.data.get('kind', '')).lower()
        review = _save_tenancy_review(tenancy, request.user, kind, request.data)
        return Response(_review_payload(review, kind), status=status.HTTP_200_OK)


class PropertyImageViewSet(viewsets.ModelViewSet):
    serializer_class = PropertyImageSerializer
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        user = self.request.user
        queryset = PropertyImage.objects.select_related('property')
        if user.is_authenticated and user.is_staff:
            return queryset
        if user.is_authenticated and can_manage(user):
            return queryset.filter(property__landlord=user)
        return queryset.filter(property__is_published=True)

    def perform_create(self, serializer):
        prop = serializer.validated_data['property']
        if not can_manage(self.request.user) or (
            not self.request.user.is_staff and prop.landlord_id != self.request.user.id
        ):
            raise PermissionDenied('You can only add images to your own properties.')
        serializer.save()

    def perform_update(self, serializer):
        image = self.get_object()
        if not self.request.user.is_staff and image.property.landlord_id != self.request.user.id:
            raise PermissionDenied('You can only update images for your properties.')
        new_property = serializer.validated_data.get('property', image.property)
        if not self.request.user.is_staff and new_property.landlord_id != self.request.user.id:
            raise PermissionDenied('You can only update images for your properties.')
        serializer.save()

    def perform_destroy(self, instance):
        if not self.request.user.is_staff and instance.property.landlord_id != self.request.user.id:
            raise PermissionDenied('You can only delete images for your properties.')
        instance.delete()


@api_view(['GET'])
@permission_classes([permissions.AllowAny])
def property_image(request, property_id, image_id):
    image = get_object_or_404(
        PropertyImage.objects.select_related('property'),
        pk=image_id,
        property_id=property_id,
    )
    user_can_view_unpublished = request.user.is_authenticated and (
        request.user.is_staff
        or request.user.is_superuser
        or image.property.landlord_id == request.user.pk
    )
    if not image.property.is_published and not user_can_view_unpublished:
        raise Http404('Image is not available.')
    return uploaded_image_response(image.image)


class UnitViewSet(viewsets.ModelViewSet):
    serializer_class = UnitSerializer
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']

    def get_permissions(self):
        if self.action in ('list', 'retrieve'):
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = Unit.objects.select_related('property')
        user = self.request.user
        if user.is_authenticated and user.is_staff:
            return queryset
        if user.is_authenticated and can_manage(user):
            return queryset.filter(Q(property__is_published=True) | Q(property__landlord=user)).distinct()
        return queryset.filter(property__is_published=True)

    def _check_owner(self, unit):
        if not self.request.user.is_staff and unit.property.landlord_id != self.request.user.id:
            raise PermissionDenied('You can only manage units in your properties.')

    def perform_create(self, serializer):
        if not can_manage(self.request.user):
            raise PermissionDenied('Only landlords can add units.')
        prop = serializer.validated_data['property']
        if not self.request.user.is_staff and prop.landlord_id != self.request.user.id:
            raise PermissionDenied('You can only add units to your properties.')
        serializer.save()

    def perform_update(self, serializer):
        unit = self.get_object()
        self._check_owner(unit)
        new_property = serializer.validated_data.get('property', unit.property)
        if new_property.pk != unit.property_id:
            raise ValidationError({'property': 'A unit cannot be moved to another property.'})
        serializer.save()

    def perform_destroy(self, instance):
        self._check_owner(instance)
        if instance.tenancies.exists():
            raise ValidationError('Cannot delete a unit with tenancy history.')
        instance.delete()


class TenancyViewSet(viewsets.ModelViewSet):
    serializer_class = TenancySerializer
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return Tenancy.objects.none()
        if user.is_staff:
            return Tenancy.objects.select_related('tenant', 'unit', 'unit__property')
        if can_manage(user):
            return Tenancy.objects.filter(unit__property__landlord=user).select_related('tenant', 'unit')
        return Tenancy.objects.filter(tenant=user).select_related('unit', 'unit__property')

    def perform_create(self, serializer):
        user = self.request.user
        if not can_manage(user):
            raise PermissionDenied('Only landlords can assign tenancies.')
        unit = serializer.validated_data['unit']
        if not user.is_staff and unit.property.landlord_id != user.id:
            raise PermissionDenied('You can only assign units in your properties.')
        if getattr(getattr(serializer.validated_data['tenant'], 'profile', None), 'role', 'TENANT') != 'TENANT':
            raise ValidationError({'tenant': 'Choose a tenant account.'})
        status_value = 'ACTIVE' if serializer.validated_data['start_date'] <= timezone.localdate() else 'UPCOMING'
        tenancy = serializer.save(
            status=status_value,
            deposit_required=unit.deposit_required,
            deposit_paid=Decimal('0'),
        )
        if status_value == 'ACTIVE':
            ensure_rent_charges_through_today(Tenancy.objects.filter(pk=tenancy.pk))
        notify(
            tenancy.tenant,
            'Tenancy assigned',
            f'Your tenancy for {tenancy.unit} has been created.',
            '/rentals/tenant/dashboard/',
        )

    def perform_update(self, serializer):
        user = self.request.user
        tenancy = self.get_object()
        if not can_manage(user) or (
            not user.is_staff and tenancy.unit.property.landlord_id != user.id
        ):
            raise PermissionDenied('You cannot update this tenancy.')
        if 'tenant' in serializer.validated_data or 'unit' in serializer.validated_data:
            raise ValidationError('The tenant and unit cannot be changed after assignment.')
        updated = serializer.save(
            status=(
                'ENDED'
                if tenancy.status == 'ENDED'
                else (
                    'UPCOMING'
                    if serializer.validated_data.get('start_date', tenancy.start_date) > timezone.localdate()
                    else 'ACTIVE'
                )
            ),
        )
        notify(updated.tenant, 'Tenancy updated', f'Your tenancy for {updated.unit} has been updated.')

    def perform_destroy(self, instance):
        user = self.request.user
        if not can_manage(user) or (
            not user.is_staff and instance.unit.property.landlord_id != user.id
        ):
            raise PermissionDenied('You cannot delete this tenancy.')
        if (
            instance.payments.exists()
            or instance.charges.exists()
            or instance.deposit_transactions.exists()
            or instance.maintenance_requests.exists()
            or instance.mpesa_transactions.exists()
        ):
            raise ValidationError('This tenancy has financial or service history and cannot be deleted. End it instead.')
        unit = instance.unit
        tenant = instance.tenant
        unit_label = str(unit)
        instance.delete()
        unit.is_occupied = unit.tenancies.filter(status__in=['ACTIVE', 'UPCOMING']).exists()
        unit.save(update_fields=['is_occupied'])
        notify(tenant, 'Tenancy deleted', f'The tenancy for {unit_label} has been deleted.')

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def end(self, request, pk=None):
        tenancy = self.get_object()
        if not can_manage(request.user) or (
            not request.user.is_staff and tenancy.unit.property.landlord_id != request.user.id
        ):
            raise PermissionDenied('You cannot end this tenancy.')
        if tenancy.status == 'ENDED':
            raise ValidationError('This tenancy has already ended.')
        tenancy.end()
        still_occupied = tenancy.unit.tenancies.filter(status__in=['ACTIVE', 'UPCOMING']).exists()
        tenancy.unit.is_occupied = still_occupied
        tenancy.unit.save(update_fields=['is_occupied'])
        notify(tenancy.tenant, 'Tenancy ended', f'Your tenancy for {tenancy.unit} has ended.')
        return Response(TenancySerializer(tenancy).data)


class BookingViewSet(viewsets.ModelViewSet):
    serializer_class = BookingSerializer
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return Booking.objects.none()
        if user.is_staff:
            return Booking.objects.select_related('tenant', 'unit', 'unit__property')
        if can_manage(user):
            return Booking.objects.filter(unit__property__landlord=user).select_related('tenant', 'unit')
        return Booking.objects.filter(tenant=user).select_related('unit', 'unit__property')

    def perform_create(self, serializer):
        unit = serializer.validated_data['unit']
        if unit.is_occupied or not unit.property.is_published:
            raise ValidationError({'unit': 'This unit is not available for booking.'})
        if user_role(self.request.user) != 'TENANT':
            raise PermissionDenied('Only tenants can request a viewing.')
        booking = serializer.save(tenant=self.request.user)
        notify(
            booking.unit.property.landlord,
            'New booking request',
            f'{self.request.user.get_full_name() or self.request.user.username} requested a viewing for {booking.unit}.',
        )

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def approve(self, request, pk=None):
        booking = self.get_object()
        if not can_manage(request.user) or (not request.user.is_staff and booking.unit.property.landlord_id != request.user.id):
            raise PermissionDenied('You cannot manage this booking.')
        if booking.status != 'PENDING' or booking.unit.is_occupied:
            raise ValidationError('This booking cannot be approved because it is no longer pending or the unit is occupied.')
        booking.status = 'APPROVED'
        booking.landlord_response = request.data.get('response', '')
        booking.responded_at = timezone.now()
        booking.save(update_fields=['status', 'landlord_response', 'responded_at'])
        notify(booking.tenant, 'Booking approved', f'Your viewing for {booking.unit} was approved.')
        return Response(BookingSerializer(booking).data)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def reject(self, request, pk=None):
        booking = self.get_object()
        if not can_manage(request.user) or (not request.user.is_staff and booking.unit.property.landlord_id != request.user.id):
            raise PermissionDenied('You cannot manage this booking.')
        if booking.status != 'PENDING':
            raise ValidationError('Only pending bookings can be rejected.')
        booking.status = 'REJECTED'
        booking.landlord_response = request.data.get('response', '')
        booking.responded_at = timezone.now()
        booking.save(update_fields=['status', 'landlord_response', 'responded_at'])
        notify(booking.tenant, 'Booking update', f'Your viewing request for {booking.unit} was declined.')
        return Response(BookingSerializer(booking).data)

    @action(detail=True, methods=['post'], permission_classes=[permissions.IsAuthenticated])
    def cancel(self, request, pk=None):
        booking = self.get_object()
        if booking.tenant_id != request.user.id:
            raise PermissionDenied('You can only cancel your own booking.')
        if booking.status not in ('PENDING', 'APPROVED'):
            raise ValidationError('This booking can no longer be cancelled.')
        booking.status = 'CANCELLED'
        booking.save(update_fields=['status'])
        return Response(BookingSerializer(booking).data)


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentSerializer

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return Payment.objects.none()
        if user.is_staff:
            return Payment.objects.all()
        if can_manage(user):
            return Payment.objects.filter(tenancy__unit__property__landlord=user)
        return Payment.objects.filter(tenant=user)


class MaintenanceViewSet(viewsets.ModelViewSet):
    serializer_class = MaintenanceSerializer
    http_method_names = ['get', 'post', 'patch', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        if not user.is_authenticated:
            return MaintenanceRequest.objects.none()
        if user.is_staff:
            return MaintenanceRequest.objects.all()
        if can_manage(user):
            return MaintenanceRequest.objects.filter(tenancy__unit__property__landlord=user)
        return MaintenanceRequest.objects.filter(tenancy__tenant=user)

    def perform_create(self, serializer):
        tenancy = serializer.validated_data['tenancy']
        if tenancy.tenant_id != self.request.user.id or tenancy.status != 'ACTIVE':
            raise PermissionDenied('Maintenance can only be reported for your active tenancy.')
        provider = serializer.validated_data.get('service_provider')
        landlord = tenancy.unit.property.landlord
        if provider and provider.landlord_id != landlord.id:
            raise ValidationError({'service_provider': 'Choose a provider listed by your landlord.'})
        if provider and not provider.email:
            raise ValidationError({'service_provider': 'This provider needs an email address before a request can be sent.'})
        item = serializer.save()
        notify(
            landlord,
            'New service request' if provider else 'Maintenance request',
            f'{self.request.user.get_full_name() or self.request.user.username} reported: {item.description}',
        )
        notify(self.request.user, 'Service request submitted', f'Your request for {item.category} was submitted.')
        if provider:
            notify_service_provider(
                item,
                f'Service request: {item.category}',
                (
                    f'{self.request.user.get_full_name() or self.request.user.username} requested {item.category} '
                    f'at {tenancy.unit.property.name}, unit {tenancy.unit.unit_number}.\n\n'
                    f'{item.description}\n\n'
                    f'Tenant contact: {self.request.user.profile.phone or "Not provided"} '
                    f'({self.request.user.email})'
                ),
            )

    def partial_update(self, request, *args, **kwargs):
        item = self.get_object()
        if not can_manage(request.user) or (not request.user.is_staff and item.tenancy.unit.property.landlord_id != request.user.id):
            raise PermissionDenied('You cannot update this maintenance request.')
        allowed = {'status', 'assigned_to', 'resolution_notes'}
        if set(request.data.keys()) - allowed:
            raise ValidationError('Only status, assignment, and resolution notes may be updated.')
        assignee_id = request.data.get('assigned_to')
        if assignee_id not in (None, '') and str(assignee_id) != str(item.tenancy.unit.property.landlord_id):
            raise ValidationError({'assigned_to': 'Currently, maintenance can only be assigned to the property owner.'})
        response = super().partial_update(request, *args, **kwargs)
        item.refresh_from_db()
        notify(item.tenancy.tenant, 'Maintenance update', f'Your request is now {item.get_status_display()}.')
        notify_service_provider(
            item,
            f'Service request update: {item.get_status_display()}',
            f'The service request for {item.category} at {item.tenancy.unit} is now {item.get_status_display()}.',
        )
        return response


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def dashboard_summary(request):
    user = request.user
    if user.is_staff or user.is_superuser:
        properties = Property.objects.all()
        tenancies = Tenancy.objects.all()
        ensure_rent_charges_through_today(tenancies)
        bookings = Booking.objects.all()
        maintenance = MaintenanceRequest.objects.all()
        payments = Payment.objects.filter(status='SUCCESS')
        total_charges = RentCharge.objects.aggregate(total=Sum('amount'))['total'] or Decimal('0')
        total_paid = payments.aggregate(total=Sum('amount'))['total'] or Decimal('0')
        rent_outstanding = max(total_charges - total_paid, Decimal('0'))
        deposit_outstanding = deposit_outstanding_for(tenancies)
        return Response({
            'role': 'ADMIN',
            'properties': properties.count(),
            'users': User.objects.count(),
            'landlords': User.objects.filter(profile__role='LANDLORD').count(),
            'tenants': User.objects.filter(profile__role='TENANT').count(),
            'units': Unit.objects.count(),
            'occupied': Unit.objects.filter(is_occupied=True).count(),
            'vacant': Unit.objects.filter(is_occupied=False).count(),
            'tenancies': tenancies.count(),
            'bookings_pending': bookings.filter(status='PENDING').count(),
            'maintenance_open': maintenance.exclude(status__in=['RESOLVED', 'CLOSED']).count(),
            'payments_total': total_paid,
            'rent_outstanding_balance': rent_outstanding,
            'deposit_outstanding_balance': deposit_outstanding,
            'outstanding_balance': rent_outstanding + deposit_outstanding,
            'recent_activity': dashboard_activity(user),
            'monthly_activity': dashboard_monthly_activity(user),
        })

    role = user_role(user)
    if role in ('LANDLORD', 'CARETAKER'):
        properties = Property.objects.filter(landlord=user)
        unit_ids = Unit.objects.filter(property__in=properties).values('id')
        tenancies = Tenancy.objects.filter(unit__property__landlord=user)
        ensure_rent_charges_through_today(tenancies)
        payments = Payment.objects.filter(tenancy__unit__property__landlord=user, status='SUCCESS')
        total_charges = RentCharge.objects.filter(
            tenancy__unit__property__landlord=user,
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')
        total_paid = payments.aggregate(total=Sum('amount'))['total'] or Decimal('0')
        rent_outstanding = max(total_charges - total_paid, Decimal('0'))
        deposit_outstanding = deposit_outstanding_for(tenancies)
        return Response({
            'role': role,
            'properties': properties.count(),
            'units': Unit.objects.filter(property__in=properties).count(),
            'occupied': Unit.objects.filter(property__in=properties, is_occupied=True).count(),
            'vacant': Unit.objects.filter(property__in=properties, is_occupied=False).count(),
            'tenants': Tenancy.objects.filter(unit_id__in=unit_ids, status='ACTIVE').values('tenant').distinct().count(),
            'bookings_pending': Booking.objects.filter(unit_id__in=unit_ids, status='PENDING').count(),
            'maintenance_open': MaintenanceRequest.objects.filter(tenancy__unit_id__in=unit_ids).exclude(status__in=['RESOLVED', 'CLOSED']).count(),
            'payments_total': total_paid,
            'rent_outstanding_balance': rent_outstanding,
            'deposit_outstanding_balance': deposit_outstanding,
            'outstanding_balance': rent_outstanding + deposit_outstanding,
            'recent_activity': dashboard_activity(user),
            'monthly_activity': dashboard_monthly_activity(user),
        })

    tenancies = Tenancy.objects.filter(tenant=user)
    ensure_rent_charges_through_today(tenancies)
    payments = Payment.objects.filter(tenant=user, status='SUCCESS')
    total_charges = RentCharge.objects.filter(tenancy__tenant=user).aggregate(total=Sum('amount'))['total'] or Decimal('0')
    total_paid = payments.aggregate(total=Sum('amount'))['total'] or Decimal('0')
    rent_outstanding = max(total_charges - total_paid, Decimal('0'))
    deposit_outstanding = deposit_outstanding_for(tenancies)
    current_tenancy = tenancies.filter(status='ACTIVE').select_related(
        'unit__property',
    ).order_by('-start_date').first()
    next_payment_date = RentCharge.objects.filter(
        tenancy__tenant=user, is_paid=False,
    ).order_by('due_date').values_list('due_date', flat=True).first()
    return Response({
        'role': 'TENANT',
        'tenancies': TenancySerializer(tenancies, many=True).data,
        'bookings': BookingSerializer(Booking.objects.filter(tenant=user), many=True).data,
        'payments': PaymentSerializer(payments, many=True).data,
        'maintenance_open': MaintenanceRequest.objects.filter(tenancy__in=tenancies).exclude(status__in=['RESOLVED', 'CLOSED']).count(),
        'unread_notifications': Notification.objects.filter(user=user, is_read=False).count(),
        'rent_outstanding_balance': rent_outstanding,
        'deposit_outstanding_balance': deposit_outstanding,
        'outstanding_balance': rent_outstanding + deposit_outstanding,
        'payments_total': total_paid,
        'current_property': current_tenancy.unit.property.name if current_tenancy else None,
        'current_unit': current_tenancy.unit.unit_number if current_tenancy else None,
        'next_payment_date': next_payment_date,
        'recent_activity': dashboard_activity(user),
        'monthly_activity': dashboard_monthly_activity(user),
    })


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def notifications(request):
    items = Notification.objects.filter(user=request.user)
    return Response([{
        'id': item.pk,
        'title': item.title,
        'body': item.body,
        'link': item.link,
        'is_read': item.is_read,
        'created_at': item.created_at,
    } for item in items])


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def landlord_tenants(request):
    if not can_manage(request.user):
        raise PermissionDenied('Only landlords can search for tenants.')
    tenants = User.objects.filter(profile__role='TENANT', is_active=True).order_by('username')
    return Response([{
        'id': tenant.pk,
        'username': tenant.username,
        'name': tenant.get_full_name() or tenant.username,
    } for tenant in tenants])


def _next_rent_charge(tenancy):
    """Return the oldest unpaid charge, or create the current/next month charge."""
    for charge in tenancy.charges.order_by('month'):
        paid = charge.payments.filter(status='SUCCESS').aggregate(total=Sum('amount'))['total'] or Decimal('0')
        if paid < charge.amount:
            return charge

    today = timezone.localdate()
    month = today.replace(day=1)
    latest = tenancy.charges.order_by('-month').values_list('month', flat=True).first()
    if latest and latest >= month:
        month = (latest.replace(day=28) + timedelta(days=4)).replace(day=1)
    charge, _ = RentCharge.objects.get_or_create(
        tenancy=tenancy,
        month=month,
        defaults={'amount': tenancy.monthly_rent, 'due_date': month},
    )
    return charge


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def record_payment(request):
    user = request.user
    if not can_manage(user):
        raise PermissionDenied('Only landlords can record payments.')
    tenancy_id = request.data.get('tenancy')
    reference = str(request.data.get('reference', '')).strip()
    method = str(request.data.get('method', '')).upper()
    try:
        amount = Decimal(str(request.data.get('amount', '0')))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError({'amount': 'Enter a valid payment amount.'}) from exc
    tenancy = get_object_or_404(Tenancy, pk=tenancy_id)
    if not user.is_staff and tenancy.unit.property.landlord_id != user.id:
        raise PermissionDenied('You can only record payments for your properties.')
    if method not in ('CASH', 'BANK'):
        raise ValidationError({'method': 'Manual payments must use cash or bank.'})
    if amount <= 0 or not reference:
        raise ValidationError({'detail': 'Amount must be positive and reference is required.'})
    if Payment.objects.filter(reference=reference).exists():
        raise ValidationError({'reference': 'This reference has already been used.'})

    ensure_rent_charges_through_today(Tenancy.objects.filter(pk=tenancy.pk))
    outstanding = compute_outstanding_balance(tenancy)
    if amount > outstanding:
        raise ValidationError({'amount': f'Payment cannot exceed the outstanding balance of {outstanding}.'})
    if not amount.is_finite() or amount <= 0:
        raise ValidationError({'amount': 'Enter a positive payment amount.'})
    try:
        record_successful_payment(tenancy, amount, method, reference, user)
    except ValueError as exc:
        raise ValidationError({'amount': str(exc)}) from exc
    notify(tenancy.tenant, 'Payment recorded', f'A payment of KSh {amount} has been recorded.')
    return Response({'ok': True, 'amount': str(amount), 'outstanding': str(outstanding - amount)}, status=status.HTTP_201_CREATED)


def _normalize_mpesa_phone(value):
    try:
        return normalize_phone(value)
    except ValueError:
        raise ValidationError({'phone': 'Enter a valid Kenyan mobile number.'})


def _mpesa_callback_url(request):
    return get_callback_url(request, reverse('api_mpesa_callback'))


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def mpesa_initiate(request):
    if user_role(request.user) != 'TENANT':
        raise PermissionDenied('Only tenants can initiate rent payments.')

    tenancy = get_object_or_404(
        Tenancy.objects.select_related('tenant'),
        pk=request.data.get('tenancy'),
        tenant=request.user,
        status='ACTIVE',
    )
    try:
        amount = Decimal(str(request.data.get('amount', '0')))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError({'amount': 'Enter a valid payment amount.'}) from exc
    if not amount.is_finite() or amount <= 0 or amount != amount.to_integral_value():
        raise ValidationError({'amount': 'Enter a positive amount in whole Kenyan shillings.'})

    phone = _normalize_mpesa_phone(request.data.get('phone', ''))
    ensure_rent_charges_through_today(Tenancy.objects.filter(pk=tenancy.pk))
    outstanding = compute_outstanding_balance(tenancy)
    if outstanding <= 0:
        raise ValidationError({'amount': 'There is no outstanding rent or deposit balance.'})
    if amount > outstanding:
        raise ValidationError({'amount': f'Payment cannot exceed the outstanding balance of {outstanding}.'})

    try:
        callback_url = _mpesa_callback_url(request)
        response = stk_push(
            phone,
            amount,
            f'TENANCY-{tenancy.pk}',
            callback_url,
        )
        checkout_id = response['CheckoutRequestID']
        transaction = MpesaTransaction.objects.create(
            checkout_request_id=checkout_id,
            merchant_request_id=response.get('MerchantRequestID', ''),
            tenancy=tenancy,
            phone=phone,
            amount=amount,
            raw_callback=response,
        )
    except ImproperlyConfigured as exc:
        logger.exception('M-Pesa initiation is missing required configuration.')
        return Response(
            {'detail': str(exc)},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    except MpesaAPIError as exc:
        logger.warning('Safaricom rejected an STK Push request: %s', exc)
        return Response(
            {'detail': str(exc)},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    except (RequestException, KeyError, TypeError, ValueError) as exc:
        logger.exception('M-Pesa request could not be initiated.')
        return Response(
            {'detail': 'M-Pesa could not start this payment. Please try again later.'},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    return Response({
        'checkout_request_id': transaction.checkout_request_id,
        'status': transaction.status,
        'customer_message': response.get('CustomerMessage', 'Check your phone to complete the M-Pesa payment.'),
    }, status=status.HTTP_202_ACCEPTED)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def mpesa_transaction_status(request, checkout_id):
    transactions = MpesaTransaction.objects.filter(checkout_request_id=checkout_id)
    if not (request.user.is_staff or request.user.is_superuser):
        transactions = transactions.filter(tenancy__tenant=request.user)
    transaction = get_object_or_404(transactions)
    return Response({
        'status': transaction.status,
        'receipt': transaction.mpesa_receipt_number,
    })


@api_view(['GET', 'POST'])
@permission_classes([permissions.IsAuthenticated])
def rent_charges(request):
    user = request.user
    if request.method == 'GET':
        charges = RentCharge.objects.select_related('tenancy', 'tenancy__tenant', 'tenancy__unit')
        if user.is_staff:
            pass
        elif can_manage(user):
            charges = charges.filter(tenancy__unit__property__landlord=user)
        else:
            charges = charges.filter(tenancy__tenant=user)
        return Response([{
            'id': charge.pk,
            'tenancy': charge.tenancy_id,
            'tenant': charge.tenancy.tenant.get_full_name() or charge.tenancy.tenant.username,
            'unit': str(charge.tenancy.unit),
            'month': charge.month,
            'amount': charge.amount,
            'due_date': charge.due_date,
            'grace_days': charge.grace_days,
            'is_paid': charge.is_paid,
        } for charge in charges.order_by('-month')])

    if not can_manage(user):
        raise PermissionDenied('Only landlords can generate rent charges.')
    month = timezone.localdate().replace(day=1)
    tenancies = Tenancy.objects.filter(status='ACTIVE')
    if not user.is_staff:
        tenancies = tenancies.filter(unit__property__landlord=user)
    created = 0
    for tenancy in tenancies:
        _, was_created = RentCharge.objects.get_or_create(
            tenancy=tenancy,
            month=month,
            defaults={'amount': tenancy.monthly_rent, 'due_date': month},
        )
        created += int(was_created)
    return Response({'created': created}, status=status.HTTP_201_CREATED)


@api_view(['GET', 'POST'])
@permission_classes([permissions.IsAuthenticated])
def deposit_ledger(request):
    user = request.user
    entries = DepositTransaction.objects.select_related('tenancy', 'tenancy__unit', 'tenancy__tenant')
    if user.is_staff:
        pass
    elif can_manage(user):
        entries = entries.filter(tenancy__unit__property__landlord=user)
    else:
        entries = entries.filter(tenancy__tenant=user)

    if request.method == 'GET':
        return Response([{
            'id': entry.pk,
            'tenancy': entry.tenancy_id,
            'tenant': entry.tenancy.tenant.get_full_name() or entry.tenancy.tenant.username,
            'unit': str(entry.tenancy.unit),
            'transaction_type': entry.transaction_type,
            'amount': entry.amount,
            'reason': entry.reason,
            'created_at': entry.created_at,
        } for entry in entries.order_by('-created_at')])

    if not can_manage(user):
        raise PermissionDenied('Only landlords can record deposit transactions.')
    tenancy = get_object_or_404(Tenancy, pk=request.data.get('tenancy'))
    if not user.is_staff and tenancy.unit.property.landlord_id != user.id:
        raise PermissionDenied('You can only manage deposits for your properties.')
    try:
        amount = Decimal(str(request.data.get('amount', '0')))
    except Exception as exc:
        raise ValidationError({'amount': 'Enter a valid amount.'}) from exc
    reason = str(request.data.get('reason', '')).strip()
    kind = str(request.data.get('transaction_type', '')).upper()
    if amount <= 0 or not reason or kind not in ('RECEIVED', 'DEDUCTION', 'REFUND'):
        raise ValidationError({'detail': 'Choose a valid transaction, positive amount, and reason.'})
    received = tenancy.deposit_transactions.filter(transaction_type='RECEIVED').aggregate(total=Sum('amount'))['total'] or Decimal('0')
    balance = tenancy.deposit_paid + received
    deductions = tenancy.deposit_transactions.filter(transaction_type='DEDUCTION').aggregate(total=Sum('amount'))['total'] or Decimal('0')
    refunds = tenancy.deposit_transactions.filter(transaction_type='REFUND').aggregate(total=Sum('amount'))['total'] or Decimal('0')
    balance -= deductions + refunds
    if kind in ('DEDUCTION', 'REFUND') and amount > balance:
        raise ValidationError({'amount': f'Transaction exceeds the current deposit balance of {balance}.'})
    entry = DepositTransaction.objects.create(
        tenancy=tenancy,
        transaction_type=kind,
        amount=amount,
        reason=reason,
        created_by=user,
    )
    return Response({'id': entry.pk, 'transaction_type': entry.transaction_type, 'amount': str(entry.amount)}, status=status.HTTP_201_CREATED)


@api_view(['GET', 'POST'])
@permission_classes([permissions.IsAuthenticated])
def service_providers(request):
    user = request.user
    if request.method == 'GET':
        if user.is_staff:
            providers = ServiceProvider.objects.all()
        elif can_manage(user):
            providers = ServiceProvider.objects.filter(landlord=user)
        else:
            landlord_ids = Tenancy.objects.filter(
                tenant=user,
                status='ACTIVE',
            ).values('unit__property__landlord_id')
            providers = ServiceProvider.objects.filter(
                landlord_id__in=landlord_ids,
                email__gt='',
            )
        return Response(ServiceProviderSerializer(providers, many=True).data)
    if not can_manage(user):
        raise PermissionDenied('Only landlords can add service providers.')
    serializer = ServiceProviderSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    item = serializer.save(landlord=user)
    return Response(ServiceProviderSerializer(item).data, status=status.HTTP_201_CREATED)


@api_view(['PATCH'])
@permission_classes([permissions.IsAuthenticated])
def service_provider_detail(request, provider_id):
    user = request.user
    if not can_manage(user):
        raise PermissionDenied('Only landlords can update service providers.')
    providers = ServiceProvider.objects.all() if user.is_staff else ServiceProvider.objects.filter(landlord=user)
    item = get_object_or_404(providers, pk=provider_id)
    serializer = ServiceProviderSerializer(item, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    item = serializer.save()
    return Response(ServiceProviderSerializer(item).data)


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def mark_notification_read(request, notification_id):
    item = get_object_or_404(Notification, pk=notification_id, user=request.user)
    item.is_read = True
    item.save(update_fields=['is_read'])
    return Response({'id': item.pk, 'is_read': True})


@api_view(['GET'])
@permission_classes([permissions.IsAdminUser])
def staff_dashboard_summary(request):
    return dashboard_summary(request)

