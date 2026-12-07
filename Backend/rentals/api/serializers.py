from django.contrib.auth.models import User
from django.conf import settings
from django.urls import reverse
from rest_framework import serializers

from rentals.models import (
    Booking, MaintenanceRequest, Payment, Property, PropertyImage,
    ServiceProvider, Tenancy, Unit, UserProfile,
)


class UnitSerializer(serializers.ModelSerializer):
    property = serializers.PrimaryKeyRelatedField(queryset=Property.objects.all())
    type_label = serializers.CharField(source='get_unit_type_display', read_only=True)

    class Meta:
        model = Unit
        fields = [
            'id', 'property', 'unit_number', 'floor', 'unit_type', 'type_label',
            'monthly_rent', 'deposit_required', 'is_occupied',
            'is_self_contained', 'description', 'availability_date',
        ]
        read_only_fields = ['is_occupied']


class PropertyImageSerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = PropertyImage
        fields = ['id', 'property', 'image', 'image_url', 'video', 'is_primary']

    def get_image_url(self, obj):
        request = self.context.get('request')
        if not request or not obj.image:
            return ''
        return request.build_absolute_uri(
            reverse('api_property_image', args=(obj.property_id, obj.pk)),
        )


class PropertySerializer(serializers.ModelSerializer):
    units = UnitSerializer(many=True, read_only=True)
    images = PropertyImageSerializer(many=True, read_only=True)
    landlord_name = serializers.CharField(source='landlord.get_full_name', read_only=True)
    vacant_units = serializers.SerializerMethodField()

    class Meta:
        model = Property
        fields = [
            'id', 'landlord', 'landlord_name', 'name', 'description', 'county',
            'town', 'location', 'directions', 'map_location',
            'caretaker_contact', 'is_published', 'units', 'images',
            'vacant_units', 'created_at',
        ]
        read_only_fields = ['landlord', 'created_at']

    def get_vacant_units(self, obj):
        return obj.units.filter(is_occupied=False).count()


class TenancySerializer(serializers.ModelSerializer):
    tenant_name = serializers.CharField(source='tenant.get_full_name', read_only=True)
    unit_label = serializers.SerializerMethodField()
    landlord_id = serializers.IntegerField(source='unit.property.landlord_id', read_only=True)

    class Meta:
        model = Tenancy
        fields = [
            'id', 'tenant', 'tenant_name', 'unit', 'unit_label', 'landlord_id',
            'start_date', 'end_date', 'monthly_rent', 'deposit_required', 'deposit_paid', 'status',
            'created_at',
        ]
        read_only_fields = ['created_at', 'status', 'deposit_required', 'deposit_paid']

    def get_unit_label(self, obj):
        return str(obj.unit)


class BookingSerializer(serializers.ModelSerializer):
    unit_label = serializers.SerializerMethodField()
    tenant_name = serializers.CharField(source='tenant.get_full_name', read_only=True)

    class Meta:
        model = Booking
        fields = [
            'id', 'tenant', 'tenant_name', 'unit', 'unit_label',
            'requested_viewing_date', 'status', 'message', 'landlord_response',
            'created_at', 'responded_at',
        ]
        read_only_fields = ['tenant', 'status', 'landlord_response', 'created_at', 'responded_at']

    def get_unit_label(self, obj):
        return str(obj.unit)


class PaymentSerializer(serializers.ModelSerializer):
    tenant_name = serializers.CharField(source='tenant.get_full_name', read_only=True)
    unit_label = serializers.CharField(source='tenancy.unit', read_only=True)

    class Meta:
        model = Payment
        fields = ['id', 'tenant', 'tenant_name', 'unit_label', 'tenancy', 'rent_charge', 'amount', 'method', 'reference', 'status', 'paid_at']
        read_only_fields = fields


class MaintenanceSerializer(serializers.ModelSerializer):
    property_name = serializers.CharField(source='tenancy.unit.property.name', read_only=True)
    unit_label = serializers.CharField(source='tenancy.unit.unit_number', read_only=True)
    service_provider_name = serializers.CharField(source='service_provider.name', read_only=True)
    tenant_name = serializers.CharField(source='tenancy.tenant.get_full_name', read_only=True)

    class Meta:
        model = MaintenanceRequest
        fields = [
            'id', 'tenancy', 'tenant_name', 'property_name', 'unit_label',
            'service_provider', 'service_provider_name', 'category',
            'description', 'photo', 'priority', 'status', 'assigned_to',
            'resolution_notes', 'created_at', 'updated_at',
        ]
        read_only_fields = ['status', 'assigned_to', 'resolution_notes', 'created_at', 'updated_at']


class ServiceProviderSerializer(serializers.ModelSerializer):
    landlord_id = serializers.IntegerField(read_only=True)
    landlord_name = serializers.CharField(source='landlord.get_full_name', read_only=True)
    email = serializers.EmailField(required=True)

    class Meta:
        model = ServiceProvider
        fields = ['id', 'landlord_id', 'landlord_name', 'name', 'category', 'phone', 'email', 'notes']
        read_only_fields = ['id']


class RegistrationSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=[('TENANT', 'Tenant'), ('LANDLORD', 'Landlord')], default='TENANT')

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError('This username is already in use.')
        return value

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('This email is already in use.')
        return value

    def create(self, validated_data):
        phone = validated_data.pop('phone', '')
        role = validated_data.pop('role', 'TENANT')
        password = validated_data.pop('password')
        user = User.objects.create_user(password=password, **validated_data)
        UserProfile.objects.filter(user=user).update(phone=phone, role=role)
        return user


class AccountProfileSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    county = serializers.CharField(max_length=100, required=False, allow_blank=True)
    profile_photo = serializers.ImageField(required=False)

    def validate_email(self, value):
        value = value.strip().lower()
        if not value:
            return value
        if User.objects.filter(email__iexact=value).exclude(pk=self.instance.pk).exists():
            raise serializers.ValidationError('This email is already in use.')
        return value

    def update(self, instance, validated_data):
        profile = instance.profile
        profile_fields = ('phone', 'county')
        user_fields = ('first_name', 'last_name', 'email')
        email_changed = (
            'email' in validated_data
            and bool(validated_data['email'])
            and validated_data['email'].lower() != instance.email.lower()
        )
        for field in user_fields:
            if field in validated_data:
                setattr(instance, field, validated_data[field])
        for field in profile_fields:
            if field in validated_data:
                setattr(profile, field, validated_data[field])
        if 'profile_photo' in validated_data:
            profile.profile_photo = validated_data['profile_photo']
        if email_changed:
            profile.email_verified = not settings.EMAIL_VERIFICATION_REQUIRED
        instance.save()
        profile.save()
        return instance
