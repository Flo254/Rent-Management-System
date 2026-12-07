from decimal import Decimal
from datetime import timedelta

from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import RentCharge, Tenancy


def ensure_rent_charges_through_today(tenancies, today=None):
    """Create any missing monthly rent charges since active tenancies began."""
    today = today or timezone.localdate()
    active = tenancies.filter(status='ACTIVE', start_date__lte=today).filter(
        Q(end_date__isnull=True) | Q(end_date__gte=today.replace(day=1)),
    ).select_related('unit')
    created = 0
    for tenancy in active:
        month = tenancy.start_date.replace(day=1)
        last_month = today.replace(day=1)
        if tenancy.end_date:
            last_month = min(last_month, tenancy.end_date.replace(day=1))
        while month <= last_month:
            _, was_created = RentCharge.objects.get_or_create(
                tenancy=tenancy,
                month=month,
                defaults={'amount': tenancy.monthly_rent, 'due_date': month},
            )
            created += int(was_created)
            month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return created


def deposit_outstanding_for(tenancies):
    """Sum unpaid required deposits after assignment payments and receipts."""
    outstanding = Decimal('0')
    tenancies = tenancies.filter(status__in=['ACTIVE', 'UPCOMING'])
    zero = Value(Decimal('0'), output_field=DecimalField(max_digits=12, decimal_places=2))
    annotated = tenancies.select_related('unit').annotate(
        deposit_received=Coalesce(
            Sum(
                'deposit_transactions__amount',
                filter=Q(deposit_transactions__transaction_type='RECEIVED'),
            ),
            zero,
        ),
    )
    for tenancy in annotated.iterator(chunk_size=200):
        outstanding += max(
            tenancy.deposit_required - tenancy.deposit_paid - tenancy.deposit_received,
            Decimal('0'),
        )
    return outstanding


def total_outstanding_for_tenancy(tenancy, rent_outstanding):
    return rent_outstanding + deposit_outstanding_for(Tenancy.objects.filter(pk=tenancy.pk))
