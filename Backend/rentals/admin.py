from django.contrib import admin
from .models import (
    UserProfile, Property, Unit, PropertyImage, PropertyPolicy, Tenancy,
    Booking, RentCharge, Payment, MpesaTransaction, DepositTransaction,
    MaintenanceRequest, ServiceProvider, Notification,
)


class UnitInline(admin.TabularInline):
    model = Unit
    extra = 0


class PropertyImageInline(admin.TabularInline):
    model = PropertyImage
    extra = 0


class PropertyPolicyInline(admin.StackedInline):
    model = PropertyPolicy
    extra = 0


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):
    list_display = ('name', 'landlord', 'county', 'town', 'is_published')
    list_filter = ('is_published', 'county')
    search_fields = ('name', 'town', 'location')
    inlines = [UnitInline, PropertyImageInline, PropertyPolicyInline]


@admin.register(Tenancy)
class TenancyAdmin(admin.ModelAdmin):
    list_display = ('tenant', 'unit', 'start_date', 'end_date', 'status')
    list_filter = ('status',)


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('tenant', 'amount', 'method', 'reference', 'status', 'paid_at')
    list_filter = ('method', 'status')
    search_fields = ('reference', 'tenant__username')


@admin.register(RentCharge)
class RentChargeAdmin(admin.ModelAdmin):
    list_display = ('tenancy', 'month', 'amount', 'due_date', 'is_paid')


admin.site.register(UserProfile)
admin.site.register(Booking)
admin.site.register(MpesaTransaction)
admin.site.register(DepositTransaction)
admin.site.register(MaintenanceRequest)
admin.site.register(ServiceProvider)
admin.site.register(Notification)
