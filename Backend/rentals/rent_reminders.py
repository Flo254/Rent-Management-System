import calendar
from datetime import date, timedelta

from django.db.models import Q
from django.utils import timezone

from .models import Notification, Tenancy
from .notification_utils import notify


def send_month_end_rent_reminders(today=None):
    today = today or timezone.localdate()
    if today.day != calendar.monthrange(today.year, today.month)[1]:
        return {'sent': 0, 'skipped': 'not_month_end'}

    next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    month_name = next_month.strftime('%B %Y')
    due_date = next_month
    title = 'Rent due soon'
    body = f'Rent for {month_name} is due on {due_date.strftime("%B")} {due_date.day}, {due_date.year}. You can pay through your account.'

    tenancies = Tenancy.objects.filter(
        status='ACTIVE',
        start_date__lte=today,
    ).filter(Q(end_date__isnull=True) | Q(end_date__gte=due_date)).select_related('tenant')

    sent = 0
    for tenancy in tenancies:
        exists = Notification.objects.filter(
            user=tenancy.tenant,
            title=title,
            body=body,
        ).exists()
        if exists:
            continue
        notify(
            tenancy.tenant,
            title,
            body,
            '/?page=payments',
        )
        sent += 1
    return {'sent': sent, 'month': month_name}
