from django.core.management.base import BaseCommand

from rentals.rent_reminders import send_month_end_rent_reminders


class Command(BaseCommand):
    help = 'Send idempotent rent due notifications to active tenants on the last day of the month.'

    def handle(self, *args, **options):
        result = send_month_end_rent_reminders()
        if result.get('skipped'):
            self.stdout.write(self.style.WARNING('Skipped: today is not the last day of the month.'))
            return
        self.stdout.write(self.style.SUCCESS(
            f"Sent {result['sent']} reminder(s) for {result['month']}."
        ))
