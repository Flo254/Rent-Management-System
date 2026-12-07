import logging
import smtplib

from django.conf import settings
from django.core.mail import EmailMultiAlternatives

from .models import Notification


logger = logging.getLogger(__name__)


def send_email_to_address(recipient, subject, body, *, context, html_body=None):
    if not recipient:
        logger.warning('Skipped %s email because the recipient has no email address.', context)
        return False

    try:
        message = EmailMultiAlternatives(
            subject,
            body,
            settings.DEFAULT_FROM_EMAIL,
            [recipient],
        )
        if html_body:
            message.attach_alternative(html_body, 'text/html')
        sent = message.send(fail_silently=False)
    except (OSError, smtplib.SMTPException):
        logger.exception('Could not send %s email.', context)
        return False

    if sent != 1:
        logger.error('Email backend did not confirm delivery of %s email.', context)
        return False
    logger.info('Email backend accepted %s email for delivery.', context)
    return True


def notify(user, title, body, link=''):
    notification = Notification.objects.create(
        user=user,
        title=title,
        body=body,
        link=link,
    )
    send_email_to_address(
        user.email,
        title,
        body,
        context=f'notification {notification.pk} for user {user.pk}',
    )
    return notification


def notify_service_provider(maintenance, title, body):
    provider = maintenance.service_provider
    if not provider:
        return False
    return send_email_to_address(
        provider.email,
        title,
        body,
        context=f'service request {maintenance.pk} to provider {provider.pk}',
    )
