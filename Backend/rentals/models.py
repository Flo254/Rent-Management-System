# Create your models here.
from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.core.exceptions import ValidationError
from django.utils import timezone


class UserProfile(models.Model):
    """
    Extends the built-in Django User with a role and rental-specific fields.
    A profile is auto-created for every new User (see signal at bottom).
    """

    ROLE_CHOICES = [
        ('ADMIN', 'Platform Administrator'),
        ('LANDLORD', 'Landlord'),
        ('TENANT', 'Tenant'),
        ('CARETAKER', 'Caretaker'),
    ]

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='TENANT')
    phone = models.CharField(max_length=20, blank=True)
    county = models.CharField(max_length=100, blank=True)
    profile_photo = models.ImageField(upload_to='profiles/', blank=True, null=True)
    email_verified = models.BooleanField(default=True)
    google_sub = models.CharField(max_length=255, unique=True, null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"

    # ---- Convenience properties used in views/templates ----

    @property
    def is_landlord(self):
        return self.role == 'LANDLORD'

    @property
    def is_tenant(self):
        return self.role == 'TENANT'

    @property
    def is_caretaker(self):
        return self.role == 'CARETAKER'

    @property
    def is_platform_admin(self):
        return self.role == 'ADMIN' or self.user.is_superuser


# ============================================================
# SIGNALS — keep UserProfile in sync with User
# ============================================================

@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """Auto-create a UserProfile whenever a new User is created."""
    if created:
        UserProfile.objects.create(user=instance)


@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    """Ensure an existing User always has a profile (backfills old users)."""
    UserProfile.objects.get_or_create(user=instance)


class Property(models.Model):
    landlord = models.ForeignKey(User, on_delete=models.CASCADE, related_name='properties')
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    county = models.CharField(max_length=100)
    town = models.CharField(max_length=100)
    location = models.CharField(max_length=255)
    directions = models.TextField(blank=True)
    map_location = models.URLField(blank=True)
    caretaker_contact = models.CharField(max_length=100, blank=True)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    @property
    def rent_range(self):
        rents = list(self.units.values_list('monthly_rent', flat=True))
        return (min(rents), max(rents)) if rents else (None, None)


class Unit(models.Model):
    UNIT_TYPES = [
        ('SINGLE_ROOM', 'Single room'),
        ('BEDSITTER', 'Bedsitter'),
        ('ONE_BEDROOM', 'One-bedroom'),
        ('TWO_BEDROOM', 'Two-bedroom'),
        ('OTHER', 'Other'),
    ]

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name='units')
    unit_number = models.CharField(max_length=50)
    floor = models.CharField(max_length=20, blank=True)
    unit_type = models.CharField(max_length=20, choices=UNIT_TYPES)
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2)
    deposit_required = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_occupied = models.BooleanField(default=False)
    is_self_contained = models.BooleanField(default=False)
    description = models.TextField(blank=True)
    availability_date = models.DateField(null=True, blank=True)

    class Meta:
        unique_together = ('property', 'unit_number')
        ordering = ['unit_number']

    def __str__(self):
        return f"{self.property.name} - {self.unit_number}"


class PropertyImage(models.Model):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='properties/')
    video = models.URLField(blank=True)
    is_primary = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)


class PropertyPolicy(models.Model):
    property = models.OneToOneField(Property, on_delete=models.CASCADE, related_name='policy')
    pets_allowed = models.BooleanField(default=False)
    smoking_allowed = models.BooleanField(default=False)
    children_allowed = models.BooleanField(default=True)
    quiet_hours = models.CharField(max_length=100, blank=True)
    additional_rules = models.TextField(blank=True)


class Tenancy(models.Model):
    STATUS_CHOICES = [('ACTIVE', 'Active'), ('UPCOMING', 'Upcoming'), ('ENDED', 'Ended')]
    tenant = models.ForeignKey(User, on_delete=models.PROTECT, related_name='tenancies')
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name='tenancies')
    start_date = models.DateField()
    end_date = models.DateField(
        null=True,
        blank=True,
        help_text='Leave blank for an open-ended tenancy. Rent continues until the tenancy is ended.',
    )
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2)
    deposit_required = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    deposit_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='UPCOMING')
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if self.end_date and self.end_date <= self.start_date:
            raise ValidationError({'end_date': 'End date must be after the start date.'})
        conflicts = Tenancy.objects.filter(
            unit=self.unit,
            status__in=['ACTIVE', 'UPCOMING'],
        )
        if self.end_date:
            conflicts = conflicts.filter(start_date__lt=self.end_date)
        conflicts = conflicts.filter(
            models.Q(end_date__isnull=True) | models.Q(end_date__gt=self.start_date),
        )
        if self.pk:
            conflicts = conflicts.exclude(pk=self.pk)
        if conflicts.exists():
            raise ValidationError({'unit': 'This unit is already occupied during the selected dates.'})

    def end(self, ended_on=None):
        ended_on = ended_on or timezone.localdate()
        self.status = 'ENDED'
        update_fields = ['status']
        if ended_on > self.start_date:
            self.end_date = ended_on
            update_fields.append('end_date')
        self.save(update_fields=update_fields)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
        if self.status in ('ACTIVE', 'UPCOMING'):
            self.unit.is_occupied = True
            self.unit.save(update_fields=['is_occupied'])

    def __str__(self):
        return f"{self.tenant.username} - {self.unit}"


class Booking(models.Model):
    STATUS_CHOICES = [('PENDING', 'Pending'), ('APPROVED', 'Approved'), ('REJECTED', 'Rejected'), ('CANCELLED', 'Cancelled'), ('COMPLETED', 'Completed')]
    tenant = models.ForeignKey(User, on_delete=models.CASCADE, related_name='bookings')
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name='bookings')
    requested_viewing_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    message = models.TextField(blank=True)
    landlord_response = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']


class RentCharge(models.Model):
    tenancy = models.ForeignKey(Tenancy, on_delete=models.PROTECT, related_name='charges')
    month = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    due_date = models.DateField()
    grace_days = models.PositiveIntegerField(default=10)
    is_paid = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('tenancy', 'month')


class Payment(models.Model):
    METHOD_CHOICES = [('MPESA', 'M-Pesa'), ('CASH', 'Cash'), ('BANK', 'Bank')]
    STATUS_CHOICES = [('PENDING', 'Pending'), ('SUCCESS', 'Success'), ('FAILED', 'Failed')]
    tenant = models.ForeignKey(User, on_delete=models.PROTECT, related_name='payments')
    tenancy = models.ForeignKey(Tenancy, on_delete=models.PROTECT, related_name='payments')
    rent_charge = models.ForeignKey(RentCharge, on_delete=models.PROTECT, related_name='payments', null=True, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=20, choices=METHOD_CHOICES)
    reference = models.CharField(max_length=100, unique=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    paid_at = models.DateTimeField(null=True, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='recorded_payments')


class MpesaTransaction(models.Model):
    payment = models.OneToOneField(Payment, on_delete=models.SET_NULL, null=True, blank=True, related_name='mpesa_transaction')
    tenancy = models.ForeignKey(Tenancy, on_delete=models.PROTECT, null=True, blank=True, related_name='mpesa_transactions')
    merchant_request_id = models.CharField(max_length=100, blank=True)
    checkout_request_id = models.CharField(max_length=100, unique=True)
    mpesa_receipt_number = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=20, default='PENDING')
    raw_callback = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)


class DepositTransaction(models.Model):
    TYPE_CHOICES = [('RECEIVED', 'Received'), ('DEDUCTION', 'Deduction'), ('REFUND', 'Refund')]
    tenancy = models.ForeignKey(Tenancy, on_delete=models.PROTECT, related_name='deposit_transactions')
    transaction_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=255)
    evidence = models.FileField(upload_to='deposit_evidence/', blank=True)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name='deposit_actions')
    created_at = models.DateTimeField(auto_now_add=True)


class MaintenanceRequest(models.Model):
    STATUS_CHOICES = [('PENDING', 'Pending'), ('ASSIGNED', 'Assigned'), ('IN_PROGRESS', 'In progress'), ('RESOLVED', 'Resolved'), ('CLOSED', 'Closed')]
    tenancy = models.ForeignKey(Tenancy, on_delete=models.PROTECT, related_name='maintenance_requests')
    service_provider = models.ForeignKey(
        'ServiceProvider',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='maintenance_requests',
    )
    category = models.CharField(max_length=50)
    description = models.TextField()
    photo = models.ImageField(upload_to='maintenance/', blank=True)
    priority = models.CharField(max_length=20, default='MEDIUM')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    assigned_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_maintenance')
    resolution_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class ServiceProvider(models.Model):
    landlord = models.ForeignKey(User, on_delete=models.CASCADE, related_name='service_providers')
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=50)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    notes = models.TextField(blank=True)


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=200)
    body = models.TextField()
    is_read = models.BooleanField(default=False)
    link = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class PropertyReview(models.Model):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name='reviews')
    tenant = models.ForeignKey(User, on_delete=models.CASCADE, related_name='property_reviews')
    tenancy = models.OneToOneField(
        Tenancy,
        on_delete=models.PROTECT,
        related_name='property_review',
        null=True,
        blank=True,
    )
    rating = models.PositiveSmallIntegerField()
    review = models.TextField(blank=True)
    landlord_response = models.TextField(blank=True)
    responded_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='property_review_responses',
    )
    is_reported = models.BooleanField(default=False)
    is_hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(condition=models.Q(rating__gte=1, rating__lte=5), name='property_review_rating_1_to_5'),
        ]

    def __str__(self):
        return f'{self.property} review by {self.tenant}'


class PropertyView(models.Model):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name='view_records')
    session_key = models.CharField(max_length=40)
    viewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['property', 'session_key'], name='unique_property_view_per_session'),
        ]


class ServiceReview(models.Model):
    tenancy = models.OneToOneField(
        Tenancy,
        on_delete=models.PROTECT,
        related_name='service_review',
    )
    rating = models.PositiveSmallIntegerField()
    review = models.TextField(blank=True)
    landlord_response = models.TextField(blank=True)
    responded_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='service_review_responses',
    )
    is_reported = models.BooleanField(default=False)
    is_hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(condition=models.Q(rating__gte=1, rating__lte=5), name='service_review_rating_1_to_5'),
        ]

    @property
    def tenant(self):
        return self.tenancy.tenant

    def __str__(self):
        return f'Service review for {self.tenancy}'
