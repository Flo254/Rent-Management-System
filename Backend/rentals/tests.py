import base64
import json
import tempfile
from unittest.mock import patch
from html.parser import HTMLParser
from decimal import Decimal
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.test.client import BOUNDARY, encode_multipart
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils import timezone

from .models import (
    Booking, MaintenanceRequest, MpesaTransaction, Notification, Property,
    PropertyImage, ServiceProvider, Unit, Tenancy, RentCharge, Payment,
)
from .api.auth import _get_or_create_google_user
from .mpesa import get_access_token
from .views import compute_outstanding_balance


class AnchorLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.hrefs.extend(value for name, value in attrs if name == 'href' and value)


class PlatformTestCase(TestCase):
    def setUp(self):
        self.landlord = User.objects.create_user('landlord', password='StrongPass123!')
        self.landlord.profile.role = 'LANDLORD'
        self.landlord.profile.save()
        self.other_landlord = User.objects.create_user('other', password='StrongPass123!')
        self.other_landlord.profile.role = 'LANDLORD'
        self.other_landlord.profile.save()
        self.tenant = User.objects.create_user('tenant', password='StrongPass123!')
        self.tenant.profile.role = 'TENANT'
        self.tenant.profile.save()
        self.property = Property.objects.create(
            landlord=self.landlord, name='Test Apartments', county='Nairobi',
            town='Kasarani', location='Test',
        )
        self.unit = Unit.objects.create(
            property=self.property, unit_number='A01', unit_type='BEDSITTER',
            monthly_rent=Decimal('10000'), deposit_required=Decimal('10000'),
        )

    def test_landlord_cannot_edit_other_property(self):
        self.client.login(username='other', password='StrongPass123!')
        response = self.client.get(reverse('rentals:property_edit', args=[self.property.pk]))
        self.assertEqual(response.status_code, 404)

    def test_private_page_redirects_logged_out_user(self):
        response = self.client.get(reverse('rentals:landlord_dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)

    def test_site_root_redirects_to_the_rentals_homepage(self):
        response = self.client.get('/')
        self.assertRedirects(response, reverse('rentals:home'))

    def test_dashboard_date_is_marked_for_daily_refresh(self):
        self.client.force_login(self.tenant)
        response = self.client.get(reverse('rentals:tenant_dashboard'))
        self.assertContains(
            response,
            '<time class="dashboard-date" data-current-date>',
            html=False,
        )

    def test_tenant_dashboard_renders_monthly_rent_chart(self):
        self.client.force_login(self.tenant)

        response = self.client.get(reverse('rentals:tenant_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Rent overview')
        self.assertContains(response, 'Rent due')
        self.assertContains(response, 'dashboard-status-chart')
        self.assertContains(response, 'dashboard-current-rental')
        self.assertContains(response, 'dashboard-quick-actions')

    def test_tenant_dashboard_shows_paid_share_of_total_rent(self):
        today = timezone.localdate()
        tenancy = Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today,
            end_date=today + timedelta(days=365),
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        RentCharge.objects.create(
            tenancy=tenancy,
            month=today.replace(day=1),
            amount=Decimal('10000'),
            due_date=today,
        )
        Payment.objects.create(
            tenant=self.tenant,
            tenancy=tenancy,
            amount=Decimal('4000'),
            method='CASH',
            reference='dashboard-payment',
            status='SUCCESS',
            paid_at=timezone.now(),
            recorded_by=self.landlord,
        )
        self.client.force_login(self.tenant)

        response = self.client.get(reverse('rentals:tenant_dashboard'))

        self.assertContains(response, 'style="--dashboard-status: 40%"', html=False)
        self.assertContains(response, '40%<small>Paid</small>', html=False)

    def test_landlord_dashboard_renders_monthly_rent_chart(self):
        self.client.force_login(self.landlord)

        response = self.client.get(reverse('rentals:landlord_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Rent overview')
        self.assertContains(response, 'Rent charges')
        self.assertContains(response, 'dashboard-status-chart')
        self.assertContains(response, 'dashboard-featured-grid')
        self.assertContains(response, 'dashboard-quick-actions')

    def test_footer_displays_real_support_phone_and_email_links(self):
        response = self.client.get(reverse('rentals:home'))
        self.assertContains(response, 'href="tel:+254742964267"', html=False)
        self.assertContains(response, '+254 742964267')
        self.assertContains(response, 'href="mailto:florencemwita94@gmail.com"', html=False)
        self.assertContains(response, 'florencemwita94@gmail.com')
        self.assertNotContains(response, 'href="#"', html=False)

    def test_homepage_lists_published_properties_and_rent_search(self):
        response = self.client.get(reverse('rentals:home'))

        self.assertContains(response, 'Find Your')
        self.assertContains(response, self.property.name)
        self.assertContains(response, 'KSh 10000')
        self.assertContains(response, 'name="location"', html=False)
        self.assertContains(response, 'name="property_type"', html=False)
        self.assertContains(response, reverse('rentals:property_detail', args=[self.property.pk]))

    def test_whatsapp_contact_link_is_available_on_django_pages(self):
        response = self.client.get(reverse('rentals:home'))
        self.assertContains(response, 'https://wa.me/254742964267', html=False)
        self.assertContains(response, 'Contact us on WhatsApp at +254 742964267')

    def test_login_page_offers_google_sign_in(self):
        response = self.client.get(reverse('rentals:login'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Continue with Google')

    def test_staff_login_redirects_to_operations_dashboard(self):
        staff_user = User.objects.create_user(
            'operations-staff',
            password='StrongPass123!',
            is_staff=True,
        )

        response = self.client.post(reverse('rentals:login'), {
            'username': staff_user.username,
            'password': 'StrongPass123!',
        })

        self.assertRedirects(response, reverse('staff_dashboard'))

    def test_tenant_provider_directory_only_lists_active_landlord_providers(self):
        Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=timezone.localdate() - timedelta(days=14),
            end_date=None,
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        current_provider = ServiceProvider.objects.create(
            landlord=self.landlord,
            name='Current landlord plumber',
            category='Plumbing',
            phone='+254700000000',
            email='current-provider@example.com',
        )
        ServiceProvider.objects.create(
            landlord=self.other_landlord,
            name='Unrelated landlord plumber',
            category='Plumbing',
            phone='+254711111111',
            email='unrelated-provider@example.com',
        )
        self.client.force_login(self.tenant)

        response = self.client.get(reverse('rentals:tenant_provider_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, current_provider.name)
        self.assertNotContains(response, 'Unrelated landlord plumber')
        self.assertContains(response, f'?provider={current_provider.pk}')

    def test_dashboard_links_open_for_their_account_roles(self):
        today = timezone.localdate()
        Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today,
            end_date=today + timedelta(days=365),
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )

        for user, dashboard_name in (
            (self.landlord, 'landlord_dashboard'),
            (self.tenant, 'tenant_dashboard'),
        ):
            with self.subTest(role=user.profile.role):
                self.client.force_login(user)
                dashboard = self.client.get(reverse(f'rentals:{dashboard_name}'))
                self.assertEqual(dashboard.status_code, 200)

                links = AnchorLinkParser()
                links.feed(dashboard.content.decode())
                for href in links.hrefs:
                    destination = urlsplit(href)
                    if destination.scheme or destination.netloc:
                        continue
                    if not destination.path.startswith('/rentals/'):
                        continue
                    if destination.path == reverse('rentals:logout'):
                        continue
                    with self.subTest(destination=href):
                        response = self.client.get(href, follow=True)
                        self.assertEqual(
                            response.status_code,
                            200,
                            f'{href} ended at {response.request.get("PATH_INFO")}',
                        )

    def test_password_change_redirects_to_the_existing_confirmation_page(self):
        self.client.force_login(self.tenant)
        response = self.client.post(reverse('rentals:password_change'), {
            'old_password': 'StrongPass123!',
            'new_password1': 'NewStrongPass456!',
            'new_password2': 'NewStrongPass456!',
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.request['PATH_INFO'], reverse('rentals:password_change_done'))

    def test_rent_charge_generation_requires_a_post_from_the_dashboard_form(self):
        self.client.force_login(self.landlord)
        dashboard = self.client.get(reverse('rentals:landlord_dashboard'))
        self.assertContains(
            dashboard,
            f'<form class="dashboard-shortcut-form" method="post" action="{reverse("rentals:generate_monthly_charges")}">',
            html=False,
        )
        response = self.client.get(reverse('rentals:generate_monthly_charges'))
        self.assertEqual(response.status_code, 405)
        response = self.client.post(reverse('rentals:generate_monthly_charges'), follow=True)
        self.assertEqual(response.status_code, 200)

    def test_registration_requires_login_then_routes_users_to_role_dashboard(self):
        accounts = (
            ('dashboard-tenant', 'TENANT', 'tenant_dashboard', 'Tenant Dashboard', 'Find a home'),
            ('dashboard-landlord', 'LANDLORD', 'landlord_dashboard', 'Landlord Dashboard', 'My properties'),
        )
        for username, role, dashboard_name, heading, navigation_label in accounts:
            self.client.logout()
            with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
                registration_response = self.client.post(reverse('rentals:register'), {
                    'username': username,
                    'email': f'{username}@example.com',
                    'first_name': 'Dashboard',
                    'last_name': 'User',
                    'password1': 'StrongPass123!',
                    'password2': 'StrongPass123!',
                    'role': role,
                    'phone': '',
                })
                verification_url = next(
                    line for line in mail.outbox[-1].body.splitlines()
                    if '/api/auth/verify-email/' in line
                )
            self.assertEqual(registration_response.status_code, 302)
            self.assertEqual(registration_response.url, reverse('rentals:login'))
            self.assertNotIn('_auth_user_id', self.client.session)
            self.client.get(verification_url)

            login_response = self.client.post(reverse('rentals:login'), {
                'username': username,
                'password': 'StrongPass123!',
            })
            self.assertEqual(login_response.status_code, 302)
            self.assertEqual(login_response.url, reverse(f'rentals:{dashboard_name}'))
            dashboard_response = self.client.get(login_response.url)
            self.assertEqual(dashboard_response.status_code, 200)
            self.assertContains(dashboard_response, heading)
            self.assertContains(dashboard_response, 'dashboard-sidebar')
            self.assertContains(dashboard_response, navigation_label)

    def test_api_dashboard_returns_role_scoped_workspace_summary(self):
        self.client.force_login(self.landlord)
        landlord_summary = self.client.get('/api/dashboard/').json()
        self.assertEqual(landlord_summary['role'], 'LANDLORD')
        self.assertEqual(landlord_summary['properties'], 1)
        self.assertEqual(landlord_summary['units'], 1)
        self.assertEqual(landlord_summary['vacant'], 1)
        self.assertIn('recent_activity', landlord_summary)

        self.client.force_login(self.tenant)
        tenant_summary = self.client.get('/api/dashboard/').json()
        self.assertEqual(tenant_summary['role'], 'TENANT')
        self.assertIsNone(tenant_summary['current_property'])
        self.assertIsNone(tenant_summary['current_unit'])
        self.assertEqual(tenant_summary['recent_activity'], [])

    def test_api_registration_requires_signin_before_dashboard(self):
        credentials = {
            'username': 'api-tenant',
            'email': 'api-tenant@example.com',
            'password': 'StrongPass123!',
            'first_name': 'API',
            'last_name': 'Tenant',
            'role': 'TENANT',
        }
        with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            response = self.client.post(
                '/api/auth/register/',
                data=json.dumps(credentials),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(self.client.get('/api/auth/session/').json()['user'])

        response = self.client.post(
            '/api/auth/login/',
            data=json.dumps({
                'username': credentials['username'],
                'password': credentials['password'],
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['code'], 'email_not_verified')

        user = User.objects.get(username=credentials['username'])
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        self.client.get(reverse('api_verify_email', args=(uid, token)))

        response = self.client.post(
            '/api/auth/login/',
            data=json.dumps({
                'username': credentials['username'],
                'password': credentials['password'],
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/dashboard/').json()['role'], 'TENANT')

    def test_home_feature_cards_link_to_their_destinations(self):
        response = self.client.get(reverse('rentals:home'))
        properties_url = reverse('rentals:property_list')
        login_url = reverse('rentals:login')
        self.assertContains(response, 'Find Your <span>Perfect Home</span>', html=False)
        self.assertContains(response, 'action="{}"'.format(properties_url), html=False)
        self.assertContains(response, '<option value="BEDSITTER">Bedsitter</option>', html=False)
        self.assertContains(
            response,
            '<a class="reference-benefit reference-benefit-verified" href="{}">'.format(properties_url),
            html=False,
        )
        self.assertContains(
            response,
            '<a class="reference-benefit reference-benefit-secure" href="{}">'.format(login_url),
            html=False,
        )
        self.assertContains(
            response,
            '<a class="reference-benefit reference-benefit-support" href="#contact">',
            html=False,
        )
        self.assertContains(
            response,
            '<a class="reference-benefit reference-benefit-viewings" href="{}">'.format(properties_url),
            html=False,
        )
        self.assertContains(response, 'id="about"', html=False)

    def test_secure_payments_home_card_uses_the_signed_in_role_destination(self):
        staff_user = User.objects.create_user(
            'home-staff',
            password='StrongPass123!',
            is_staff=True,
        )
        for user, destination in (
            (self.tenant, reverse('rentals:tenant_payments')),
            (self.landlord, reverse('rentals:landlord_payments')),
            (staff_user, reverse('staff_dashboard')),
        ):
            with self.subTest(role='staff' if user.is_staff else user.profile.role):
                self.client.force_login(user)
                response = self.client.get(reverse('rentals:home'))
                self.assertContains(
                    response,
                    '<a class="reference-benefit reference-benefit-secure" href="{}">'.format(destination),
                    html=False,
                )

    def test_landlord_can_upload_property_photos_from_property_management(self):
        detail_url = reverse('rentals:landlord_property_detail', args=[self.property.pk])
        self.client.force_login(self.other_landlord)
        self.assertEqual(self.client.get(detail_url).status_code, 404)

        self.client.force_login(self.landlord)
        response = self.client.get(detail_url)
        self.assertContains(response, 'Upload a property photo')
        self.assertContains(response, 'enctype="multipart/form-data"', html=False)

        image_content = base64.b64decode(
            'R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=',
        )
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(detail_url, {
                    'image': SimpleUploadedFile(
                        'rental-home.gif',
                        image_content,
                        content_type='image/gif',
                    ),
                    'is_primary': 'on',
                })
                self.assertRedirects(response, detail_url)
                uploaded_image = PropertyImage.objects.get(property=self.property)
                self.assertTrue(uploaded_image.is_primary)
                self.assertTrue(uploaded_image.image.storage.exists(uploaded_image.image.name))
                property_list = self.client.get(reverse('rentals:property_list'))
                public_detail = self.client.get(reverse(
                    'rentals:property_detail',
                    args=[self.property.pk],
                ))
                image_endpoint = reverse(
                    'api_property_image',
                    args=(self.property.pk, uploaded_image.pk),
                )
                self.assertContains(property_list, image_endpoint)
                self.assertContains(public_detail, image_endpoint)

    def test_account_profile_photo_upload_updates_api_and_django_navigation(self):
        image_content = base64.b64decode(
            'R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=',
        )
        self.client.force_login(self.tenant)

        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                payload = encode_multipart(BOUNDARY, {
                    'first_name': 'Tenant',
                    'county': 'Nairobi',
                    'profile_photo': SimpleUploadedFile(
                        'tenant-avatar.gif',
                        image_content,
                        content_type='image/gif',
                    ),
                })
                response = self.client.patch(
                    '/api/auth/profile/',
                    payload,
                    content_type=f'multipart/form-data; boundary={BOUNDARY}',
                )
                self.assertEqual(response.status_code, 200, response.content)
                self.tenant.refresh_from_db()
                self.assertEqual(self.tenant.profile.county, 'Nairobi')
                self.assertTrue(self.tenant.profile.profile_photo)
                self.assertTrue(response.json()['user']['profile_photo_url'].endswith(
                    '/api/auth/profile-photo/',
                ))
                photo_response = self.client.get('/api/auth/profile-photo/')
                self.assertEqual(photo_response.status_code, 200)
                self.assertEqual(photo_response['Content-Type'], 'image/gif')
                self.assertEqual(b''.join(photo_response.streaming_content), image_content)
                photo_response.close()

                page = self.client.get(reverse('rentals:tenant_dashboard'))
                self.assertContains(page, reverse('api_profile_photo'))
                self.assertContains(page, 'My profile')

    def test_dashboard_avatar_opens_profile_photo_picker(self):
        self.client.force_login(self.tenant)

        dashboard = self.client.get(reverse('rentals:tenant_dashboard'))
        self.assertContains(
            dashboard,
            f'<a class="dashboard-sidebar-user" href="{reverse("rentals:profile")}"',
            html=False,
        )

        profile = self.client.get(reverse('rentals:profile'))
        self.assertContains(
            profile,
            '<label class="profile-page-photo profile-photo-upload" for="id_profile_photo"',
            html=False,
        )
        self.assertContains(profile, 'id="id_profile_photo"', html=False)
        self.assertContains(profile, 'Click photo to change')
        self.assertContains(profile, 'Choose a photo, then select Save Changes to upload it.')

    def test_django_profile_form_accepts_profile_photo(self):
        image_content = base64.b64decode(
            'R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=',
        )
        self.client.force_login(self.tenant)
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(reverse('rentals:profile'), {
                    'first_name': 'Tenant',
                    'last_name': '',
                    'email': 'tenant@example.com',
                    'phone': '0712345678',
                    'county': 'Nairobi',
                    'profile_photo': SimpleUploadedFile(
                        'tenant-profile.gif',
                        image_content,
                        content_type='image/gif',
                    ),
                })
                self.assertRedirects(response, reverse('rentals:profile'))
                self.tenant.refresh_from_db()
                self.assertTrue(self.tenant.profile.profile_photo)

    def test_property_detail_displays_saved_directions_and_map(self):
        self.property.directions = 'Near the main road'
        self.property.map_location = 'https://maps.example.test/property'
        self.property.save(update_fields=['directions', 'map_location'])

        response = self.client.get(reverse('rentals:property_detail', args=[self.property.pk]))

        self.assertContains(response, 'Near the main road')
        self.assertContains(response, 'href="https://maps.example.test/property"', html=False)

    def test_property_search_filters_by_matching_unit_type_and_rent(self):
        Unit.objects.create(
            property=self.property, unit_number='A02', unit_type='SINGLE_ROOM',
            monthly_rent=Decimal('5000'), deposit_required=Decimal('5000'),
        )
        response = self.client.get(reverse('rentals:property_list'), {'location': 'Kasarani'})
        self.assertContains(response, self.property.name)
        response = self.client.get(reverse('rentals:property_list'), {'location': 'Mombasa'})
        self.assertNotContains(response, self.property.name)

        response = self.client.get(reverse('rentals:property_list'), {
            'property_type': 'bedsitter',
            'max_rent': '7000',
        })
        self.assertNotContains(response, self.property.name)

        response = self.client.get(reverse('rentals:property_list'), {
            'property_type': 'bedsitter',
            'max_rent': '10000',
        })
        self.assertContains(response, self.property.name)

    def test_mpesa_form_explains_when_tenant_has_no_payable_tenancy(self):
        self.client.force_login(self.tenant)

        response = self.client.get(reverse('rentals:mpesa_initiate'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No tenancy with outstanding rent is available for payment.')
        self.assertNotContains(response, 'id="tenancy"')

    def test_mpesa_tenancy_dropdown_lists_only_tenancies_with_outstanding_rent(self):
        today = timezone.localdate()
        tenancy = Tenancy.objects.create(
            tenant=self.tenant, unit=self.unit, start_date=today,
            end_date=today + timedelta(days=365),
            monthly_rent=Decimal('10000'), status='ACTIVE',
        )
        RentCharge.objects.create(
            tenancy=tenancy, month=today.replace(day=1),
            amount=Decimal('10000'), due_date=today,
        )
        other_unit = Unit.objects.create(
            property=self.property, unit_number='A02', unit_type='BEDSITTER',
            monthly_rent=Decimal('10000'), deposit_required=Decimal('10000'),
        )
        Tenancy.objects.create(
            tenant=self.tenant, unit=other_unit,
            start_date=today + timedelta(days=400),
            end_date=today + timedelta(days=765),
            monthly_rent=Decimal('10000'), status='UPCOMING',
        )
        self.client.force_login(self.tenant)

        response = self.client.get(reverse('rentals:mpesa_initiate'))

        self.assertContains(response, 'A01')
        self.assertContains(response, 'Balance: KSh 10000.00')
        self.assertNotContains(response, 'A02')

    def test_api_lists_published_properties_publicly(self):
        response = self.client.get('/api/properties/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]['name'], self.property.name)

    def test_dashboard_returns_six_months_of_role_scoped_activity(self):
        today = timezone.localdate()
        tenancy = Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today - timedelta(days=1),
            end_date=today + timedelta(days=365),
            monthly_rent=Decimal('5000'),
            status='ACTIVE',
        )
        RentCharge.objects.create(
            tenancy=tenancy,
            month=today.replace(day=1),
            amount=Decimal('5000'),
            due_date=today,
        )
        Payment.objects.create(
            tenant=self.tenant,
            tenancy=tenancy,
            amount=Decimal('2000'),
            method='CASH',
            reference='dashboard-month-payment',
            status='SUCCESS',
            paid_at=timezone.now(),
            recorded_by=self.landlord,
        )
        Booking.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            requested_viewing_date=today,
        )
        self.client.force_login(self.tenant)

        response = self.client.get('/api/dashboard/')

        self.assertEqual(response.status_code, 200)
        activity = response.json()['monthly_activity']
        self.assertEqual(len(activity), 6)
        self.assertEqual(
            set(activity[0]),
            {'month', 'payments', 'payment_count', 'charges', 'bookings'},
        )
        current_month = activity[-1]
        self.assertEqual(Decimal(current_month['payments']), Decimal('2000'))
        self.assertEqual(current_month['payment_count'], 1)
        self.assertEqual(Decimal(current_month['charges']), Decimal('5000'))
        self.assertEqual(current_month['bookings'], 1)

    def test_staff_dashboard_renders_platform_activity_chart(self):
        admin = User.objects.create_user(
            'platform-admin',
            password='StrongPass123!',
            is_staff=True,
        )
        self.client.force_login(admin)

        response = self.client.get('/staff/dashboard/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Bookings and payments')
        self.assertContains(response, 'Monthly successful payments and bookings')
        self.assertEqual(len(response.context['monthly_activity']), 6)

    def test_api_property_image_url_serves_uploaded_photo_without_exposing_unpublished_listings(self):
        image_content = base64.b64decode(
            'R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs=',
        )
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                image = PropertyImage.objects.create(
                    property=self.property,
                    image=SimpleUploadedFile(
                        'listing.gif',
                        image_content,
                        content_type='image/gif',
                    ),
                    is_primary=True,
                )
                listing = self.client.get('/api/properties/').json()[0]
                self.assertEqual(
                    listing['images'][0]['image_url'],
                    f'http://testserver/api/properties/{self.property.pk}/images/{image.pk}/',
                )
                image_response = self.client.get(listing['images'][0]['image_url'])
                self.assertEqual(image_response.status_code, 200)
                self.assertEqual(image_response['Content-Type'], 'image/gif')
                self.assertEqual(b''.join(image_response.streaming_content), image_content)
                image_response.close()

                self.property.is_published = False
                self.property.save(update_fields=['is_published'])
                self.assertEqual(
                    self.client.get(listing['images'][0]['image_url']).status_code,
                    404,
                )
                self.client.force_login(self.landlord)
                owner_image_response = self.client.get(listing['images'][0]['image_url'])
                self.assertEqual(owner_image_response.status_code, 200)
                owner_image_response.close()

    def test_api_prevents_another_landlord_editing_property(self):
        self.client.force_login(self.other_landlord)
        response = self.client.patch(
            f'/api/properties/{self.property.pk}/',
            data={'name': 'Changed by another landlord'},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)
        self.property.refresh_from_db()
        self.assertEqual(self.property.name, 'Test Apartments')

    def test_api_preserves_units_and_properties_with_tenancy_history(self):
        today = timezone.localdate()
        Tenancy.objects.create(
            tenant=self.tenant, unit=self.unit, start_date=today,
            end_date=today + timedelta(days=1),
            monthly_rent=Decimal('10000'), status='ENDED',
        )
        self.client.force_login(self.landlord)

        property_response = self.client.delete(f'/api/properties/{self.property.pk}/')
        unit_response = self.client.delete(f'/api/units/{self.unit.pk}/')

        self.assertEqual(property_response.status_code, 400)
        self.assertEqual(unit_response.status_code, 400)
        self.assertTrue(Property.objects.filter(pk=self.property.pk).exists())
        self.assertTrue(Unit.objects.filter(pk=self.unit.pk).exists())

    def test_staff_operations_dashboard_renders_for_staff_only(self):
        response = self.client.get('/staff/dashboard/')
        self.assertEqual(response.status_code, 302)
        self.landlord.is_staff = True
        self.landlord.save(update_fields=['is_staff'])
        self.client.force_login(self.landlord)
        response = self.client.get('/staff/dashboard/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'staff-stat-grid')
        self.assertContains(response, 'Recent maintenance requests')

    def test_overlapping_tenancies_are_rejected(self):
        today = timezone.localdate()
        Tenancy.objects.create(
            tenant=self.tenant, unit=self.unit, start_date=today,
            end_date=today.replace(year=today.year + 1),
            monthly_rent=Decimal('10000'), status='ACTIVE',
        )
        conflict = Tenancy(
            tenant=self.tenant, unit=self.unit, start_date=today,
            end_date=today.replace(year=today.year + 1),
            monthly_rent=Decimal('10000'), status='ACTIVE',
        )
        with self.assertRaises(ValidationError):
            conflict.full_clean()

    def test_open_ended_tenancy_can_be_created_and_charged_monthly(self):
        today = timezone.localdate()
        self.client.force_login(self.landlord)

        form_page = self.client.get(reverse('rentals:tenancy_create'))
        self.assertContains(form_page, 'Planned end date (optional)')
        self.assertContains(
            form_page,
            'Leave blank for an open-ended tenancy. Rent continues until the tenancy is ended.',
        )

        response = self.client.post(reverse('rentals:tenancy_create'), {
            'tenant': self.tenant.pk,
            'unit': self.unit.pk,
            'start_date': today.isoformat(),
            'end_date': '',
            'monthly_rent': '10000',
            'deposit_paid': '0',
            'status': 'ACTIVE',
        })
        self.assertRedirects(response, reverse('rentals:tenancy_list'))

        tenancy = Tenancy.objects.get(unit=self.unit)
        self.assertIsNone(tenancy.end_date)
        self.assertContains(self.client.get(reverse('rentals:tenancy_list')), 'Open-ended')

        response = self.client.post(
            reverse('rentals:generate_monthly_charges'),
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(RentCharge.objects.filter(
            tenancy=tenancy,
            month=today.replace(day=1),
        ).exists())

    def test_api_accepts_a_tenancy_without_a_planned_end_date(self):
        today = timezone.localdate()
        self.client.force_login(self.landlord)

        response = self.client.post(
            '/api/tenancies/',
            data=json.dumps({
                'tenant': self.tenant.pk,
                'unit': self.unit.pk,
                'start_date': today.isoformat(),
                'end_date': None,
                'monthly_rent': '10000',
                'deposit_paid': '0',
            }),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 201, response.content)
        self.assertIsNone(response.json()['end_date'])

    def test_open_ended_tenancy_blocks_a_later_overlapping_tenancy(self):
        today = timezone.localdate()
        Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today,
            end_date=None,
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        conflict = Tenancy(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today + timedelta(days=30),
            end_date=today + timedelta(days=395),
            monthly_rent=Decimal('10000'),
            status='UPCOMING',
        )

        with self.assertRaises(ValidationError):
            conflict.full_clean()

    def test_open_ended_tenancy_conflicts_with_an_existing_future_end_date(self):
        today = timezone.localdate()
        Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today,
            end_date=today + timedelta(days=365),
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        open_ended_conflict = Tenancy(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today + timedelta(days=30),
            end_date=None,
            monthly_rent=Decimal('10000'),
            status='UPCOMING',
        )

        with self.assertRaises(ValidationError):
            open_ended_conflict.full_clean()

    def test_ending_open_ended_tenancy_records_the_actual_end_date(self):
        today = timezone.localdate()
        tenancy = Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today - timedelta(days=30),
            end_date=None,
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        self.client.force_login(self.landlord)

        response = self.client.post(f'/api/tenancies/{tenancy.pk}/end/')

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['end_date'], today.isoformat())
        tenancy.refresh_from_db()
        self.assertEqual(tenancy.status, 'ENDED')
        self.assertEqual(tenancy.end_date, today)

    def test_django_end_action_records_the_actual_end_date(self):
        today = timezone.localdate()
        tenancy = Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today - timedelta(days=30),
            end_date=None,
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        self.client.force_login(self.landlord)

        response = self.client.get(reverse('rentals:end_tenancy', args=[tenancy.pk]))

        self.assertRedirects(response, reverse('rentals:tenancy_list'))
        tenancy.refresh_from_db()
        self.assertEqual(tenancy.status, 'ENDED')
        self.assertEqual(tenancy.end_date, today)

    def test_service_request_emails_tenant_landlord_and_provider(self):
        self.tenant.email = 'tenant@example.com'
        self.tenant.save(update_fields=['email'])
        self.landlord.email = 'landlord@example.com'
        self.landlord.save(update_fields=['email'])
        provider = ServiceProvider.objects.create(
            landlord=self.landlord,
            name='Test Plumbing',
            category='Plumbing',
            phone='+254700000000',
            email='provider@example.com',
        )
        tenancy = Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=timezone.localdate(),
            end_date=None,
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        self.client.force_login(self.tenant)

        with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            response = self.client.post('/api/maintenance/', {
                'tenancy': tenancy.pk,
                'service_provider': provider.pk,
                'category': 'Plumbing',
                'description': 'The kitchen tap is leaking.',
                'priority': 'MEDIUM',
            })
            self.assertEqual(response.status_code, 201, response.content)
            self.assertEqual(len(mail.outbox), 3)
            recipients = {message.to[0] for message in mail.outbox}

        self.assertEqual(recipients, {
            'tenant@example.com',
            'landlord@example.com',
            'provider@example.com',
        })
        request = MaintenanceRequest.objects.get()
        self.assertEqual(request.service_provider, provider)
        self.assertEqual(Notification.objects.filter(user=self.tenant).count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.landlord).count(), 1)
        other_provider = ServiceProvider.objects.create(
            landlord=self.other_landlord,
            name='Other Plumber',
            category='Plumbing',
            phone='+254711111111',
            email='other-provider@example.com',
        )
        response = self.client.post('/api/maintenance/', {
            'tenancy': tenancy.pk,
            'service_provider': other_provider.pk,
            'category': 'Plumbing',
            'description': "A request must not reach another landlord's provider.",
            'priority': 'MEDIUM',
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(MaintenanceRequest.objects.count(), 1)

    def test_landlord_can_add_email_to_an_existing_provider(self):
        provider = ServiceProvider.objects.create(
            landlord=self.landlord,
            name='Legacy plumber',
            category='Plumbing',
            phone='+254700000000',
        )
        self.client.force_login(self.landlord)

        response = self.client.patch(
            f'/api/service-providers/{provider.pk}/',
            data=json.dumps({'email': 'legacy-provider@example.com'}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200, response.content)
        provider.refresh_from_db()
        self.assertEqual(provider.email, 'legacy-provider@example.com')

    def test_api_registration_sends_email_verification_link(self):
        with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            response = self.client.post('/api/auth/register/', {
                'username': 'new-user',
                'email': 'new-user@example.com',
                'password': 'StrongPass123!',
                'first_name': 'New',
                'last_name': 'User',
                'role': 'TENANT',
            }, content_type='application/json')

        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(response.json()['email_sent'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['new-user@example.com'])
        self.assertIn('/api/auth/verify-email/', mail.outbox[0].body)
        user = User.objects.get(username='new-user')
        self.assertFalse(user.profile.email_verified)
        verification_url = next(
            line for line in mail.outbox[0].body.splitlines()
            if '/api/auth/verify-email/' in line
        )

        verification_response = self.client.get(verification_url)

        self.assertEqual(verification_response.status_code, 302)
        self.assertEqual(
            verification_response['Location'],
            'http://localhost:5173/?email_verified=success',
        )
        user.refresh_from_db()
        self.assertTrue(user.profile.email_verified)

    def test_api_resend_verification_accepts_username(self):
        user = User.objects.create_user(
            'unverified-user',
            email='unverified@example.com',
            password='StrongPass123!',
        )
        user.profile.email_verified = False
        user.profile.save(update_fields=['email_verified'])

        with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            response = self.client.post(
                '/api/auth/resend-verification/',
                data=json.dumps({'email': user.username}),
                content_type='application/json',
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['unverified@example.com'])

    def test_api_profile_email_change_requires_reverification(self):
        self.client.force_login(self.tenant)

        with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            response = self.client.patch(
                '/api/auth/profile/',
                data=json.dumps({'email': 'updated-tenant@example.com'}),
                content_type='application/json',
            )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()['email_verification_sent'])
        self.tenant.refresh_from_db()
        self.assertFalse(self.tenant.profile.email_verified)
        self.assertEqual(mail.outbox[0].to, ['updated-tenant@example.com'])

    def test_mpesa_api_initiates_only_for_own_active_tenancy(self):
        today = timezone.localdate()
        tenancy = Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today,
            end_date=None,
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        RentCharge.objects.create(
            tenancy=tenancy,
            month=today.replace(day=1),
            amount=Decimal('10000'),
            due_date=today,
        )
        self.client.force_login(self.tenant)

        callback_url = 'https://rent.example.com/api/payments/mpesa/callback/'
        with self.settings(MPESA_CALLBACK_URL=callback_url):
            with patch('rentals.api.views.stk_push') as stk_push_mock:
                stk_push_mock.return_value = {
                    'CheckoutRequestID': 'checkout-test-123',
                    'MerchantRequestID': 'merchant-test-123',
                    'CustomerMessage': 'Check your phone.',
                }
                response = self.client.post(
                    '/api/payments/mpesa/initiate/',
                    data=json.dumps({
                        'tenancy': tenancy.pk,
                        'amount': '2500',
                        'phone': '0712345678',
                    }),
                    content_type='application/json',
                )

        self.assertEqual(response.status_code, 202, response.content)
        self.assertEqual(response.json()['checkout_request_id'], 'checkout-test-123')
        self.assertEqual(response.json()['status'], 'PENDING')
        transaction = MpesaTransaction.objects.get(checkout_request_id='checkout-test-123')
        self.assertEqual(transaction.phone, '254712345678')
        self.assertEqual(transaction.amount, Decimal('2500'))
        self.assertEqual(stk_push_mock.call_args.args[3], callback_url)

    def test_mpesa_api_refuses_local_callback_without_public_https_url(self):
        today = timezone.localdate()
        tenancy = Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today,
            end_date=None,
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        RentCharge.objects.create(
            tenancy=tenancy,
            month=today.replace(day=1),
            amount=Decimal('10000'),
            due_date=today,
        )
        self.client.force_login(self.tenant)

        with self.settings(MPESA_CALLBACK_URL=''):
            with patch('rentals.api.views.stk_push') as stk_push_mock:
                response = self.client.post(
                    '/api/payments/mpesa/initiate/',
                    data=json.dumps({
                        'tenancy': tenancy.pk,
                        'amount': '2500',
                        'phone': '0712345678',
                    }),
                    content_type='application/json',
                )

        self.assertEqual(response.status_code, 503)
        self.assertIn('public HTTPS endpoint', response.json()['detail'])
        stk_push_mock.assert_not_called()

    def test_mpesa_api_rejects_amount_above_outstanding_balance(self):
        today = timezone.localdate()
        tenancy = Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today,
            end_date=None,
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        RentCharge.objects.create(
            tenancy=tenancy,
            month=today.replace(day=1),
            amount=Decimal('10000'),
            due_date=today,
        )
        self.client.force_login(self.tenant)

        with patch('rentals.api.views.stk_push') as stk_push_mock:
            response = self.client.post(
                '/api/payments/mpesa/initiate/',
                data=json.dumps({
                    'tenancy': tenancy.pk,
                    'amount': '10001',
                    'phone': '0712345678',
                }),
                content_type='application/json',
            )

        self.assertEqual(response.status_code, 400)
        stk_push_mock.assert_not_called()

    def test_mpesa_transaction_status_is_private_to_tenant(self):
        tenancy = Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=timezone.localdate(),
            end_date=None,
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        MpesaTransaction.objects.create(
            checkout_request_id='private-checkout-123',
            tenancy=tenancy,
            phone='254712345678',
            amount=Decimal('1000'),
        )
        self.client.force_login(self.other_landlord)

        response = self.client.get('/api/payments/mpesa/private-checkout-123/')

        self.assertEqual(response.status_code, 404)

    def test_mpesa_callback_creates_payment_once(self):
        today = timezone.localdate()
        tenancy = Tenancy.objects.create(
            tenant=self.tenant,
            unit=self.unit,
            start_date=today,
            end_date=None,
            monthly_rent=Decimal('10000'),
            status='ACTIVE',
        )
        charge = RentCharge.objects.create(
            tenancy=tenancy,
            month=today.replace(day=1),
            amount=Decimal('10000'),
            due_date=today,
        )
        MpesaTransaction.objects.create(
            checkout_request_id='callback-checkout-123',
            tenancy=tenancy,
            phone='254712345678',
            amount=Decimal('2500'),
        )
        callback = {
            'Body': {
                'stkCallback': {
                    'CheckoutRequestID': 'callback-checkout-123',
                    'ResultCode': 0,
                    'CallbackMetadata': {
                        'Item': [
                            {'Name': 'MpesaReceiptNumber', 'Value': 'ABC123XYZ'},
                            {'Name': 'PhoneNumber', 'Value': 254712345678},
                        ],
                    },
                },
            },
        }

        first = self.client.post(
            '/api/payments/mpesa/callback/',
            data=json.dumps(callback),
            content_type='application/json',
        )
        duplicate = self.client.post(
            '/api/payments/mpesa/callback/',
            data=json.dumps(callback),
            content_type='application/json',
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(Payment.objects.filter(tenancy=tenancy).count(), 1)
        self.assertEqual(Payment.objects.get(tenancy=tenancy).reference, 'ABC123XYZ')
        charge.refresh_from_db()
        self.assertFalse(charge.is_paid)
        transaction = MpesaTransaction.objects.get(checkout_request_id='callback-checkout-123')
        self.assertEqual(transaction.status, 'SUCCESS')
        self.assertEqual(transaction.payment.amount, Decimal('2500'))

    @patch('rentals.mpesa.requests.get')
    def test_mpesa_access_token_uses_environment_credentials(self, request_get):
        response = request_get.return_value
        response.json.return_value = {'access_token': 'test-token'}

        with self.settings(
            MPESA_ENVIRONMENT='sandbox',
            MPESA_CONSUMER_KEY='test-consumer-key',
            MPESA_CONSUMER_SECRET='test-consumer-secret',
        ):
            token, base_url = get_access_token()

        self.assertEqual(token, 'test-token')
        self.assertEqual(base_url, 'https://sandbox.safaricom.co.ke')
        self.assertIn('/oauth/v1/generate?', request_get.call_args.args[0])

    @patch('rentals.mpesa.requests.get')
    def test_mpesa_access_token_requires_configured_credentials(self, request_get):
        with self.settings(MPESA_CONSUMER_KEY='', MPESA_CONSUMER_SECRET=''):
            with self.assertRaisesMessage(
                ImproperlyConfigured,
                'Missing M-Pesa configuration: MPESA_CONSUMER_KEY, MPESA_CONSUMER_SECRET.',
            ):
                get_access_token()

        request_get.assert_not_called()

    @patch('rentals.mpesa.requests.get')
    def test_mpesa_rejects_unknown_environment(self, request_get):
        with self.settings(
            MPESA_ENVIRONMENT='prod',
            MPESA_CONSUMER_KEY='test-consumer-key',
            MPESA_CONSUMER_SECRET='test-consumer-secret',
        ):
            with self.assertRaisesMessage(
                ImproperlyConfigured,
                'MPESA_ENVIRONMENT must be sandbox or production.',
            ):
                get_access_token()

        request_get.assert_not_called()

    @override_settings(
        GOOGLE_OAUTH_CLIENT_ID='test-google-client-id',
        GOOGLE_OAUTH_CLIENT_SECRET='test-google-client-secret',
        GOOGLE_OAUTH_REDIRECT_URI='',
        GOOGLE_OAUTH_FRONTEND_URL='http://localhost:5173',
    )
    @patch('rentals.api.auth._google_identity')
    def test_google_sign_in_creates_account_with_selected_role(self, google_identity):
        google_identity.return_value = {
            'sub': 'google-subject-123',
            'email': 'new-landlord@example.com',
            'email_verified': True,
            'given_name': 'New',
            'family_name': 'Landlord',
        }
        start = self.client.get('/api/auth/google/start/?role=LANDLORD', HTTP_HOST='localhost')
        self.assertEqual(start.status_code, 302)
        state = parse_qs(urlsplit(start['Location']).query)['state'][0]

        callback = self.client.get(
            '/api/auth/google/callback/',
            {'code': 'authorization-code', 'state': state},
            HTTP_HOST='localhost',
        )

        self.assertEqual(callback.status_code, 302)
        self.assertEqual(callback['Location'], 'http://localhost:5173/?google=success')
        user = User.objects.get(email='new-landlord@example.com')
        self.assertEqual(user.profile.role, 'LANDLORD')
        self.assertEqual(user.profile.google_sub, 'google-subject-123')
        self.assertTrue(user.profile.email_verified)
        self.assertTrue('_auth_user_id' in self.client.session)
        same_user = _get_or_create_google_user(google_identity.return_value, 'TENANT')
        self.assertEqual(same_user.pk, user.pk)
        self.assertEqual(same_user.profile.role, 'LANDLORD')

    @override_settings(
        GOOGLE_OAUTH_CLIENT_ID='test-google-client-id',
        GOOGLE_OAUTH_CLIENT_SECRET='test-google-client-secret',
        GOOGLE_OAUTH_REDIRECT_URI='http://localhost:8000/api/auth/google/callback/',
        GOOGLE_OAUTH_FRONTEND_URL='',
    )
    @patch('rentals.api.auth._google_identity')
    def test_google_sign_in_preserves_localhost_alias_for_state_and_redirects(
        self,
        google_identity,
    ):
        google_identity.return_value = {
            'sub': 'google-subject-127',
            'email': 'alias-tenant@example.com',
            'email_verified': True,
            'given_name': 'Alias',
            'family_name': 'Tenant',
        }
        start = self.client.get(
            '/api/auth/google/start/?role=TENANT',
            HTTP_HOST='127.0.0.1',
            HTTP_REFERER='http://127.0.0.1:5173/',
        )
        query = parse_qs(urlsplit(start['Location']).query)
        self.assertEqual(
            query['redirect_uri'][0],
            'http://127.0.0.1/api/auth/google/callback/',
        )
        state = query['state'][0]
        self.assertEqual(self.client.session['google_oauth_state'], state)

        callback = self.client.get(
            '/api/auth/google/callback/',
            {'code': 'authorization-code', 'state': state},
            HTTP_HOST='127.0.0.1',
        )
        self.assertEqual(callback.status_code, 302)
        self.assertEqual(callback['Location'], 'http://127.0.0.1:5173/?google=success')

    @override_settings(
        GOOGLE_OAUTH_CLIENT_ID='test-google-client-id',
        GOOGLE_OAUTH_CLIENT_SECRET='test-google-client-secret',
        GOOGLE_OAUTH_REDIRECT_URI='',
        GOOGLE_OAUTH_FRONTEND_URL='http://localhost:5173',
    )
    @patch('rentals.api.auth._google_identity')
    def test_django_google_login_returns_to_role_dashboard(self, google_identity):
        google_identity.return_value = {
            'sub': 'google-django-tenant',
            'email': 'django-tenant@example.com',
            'email_verified': True,
            'given_name': 'Django',
            'family_name': 'Tenant',
        }
        login_url = reverse('rentals:login')
        start = self.client.get(
            '/api/auth/google/start/?role=TENANT',
            HTTP_HOST='localhost:8000',
            HTTP_REFERER=f'http://localhost:8000{login_url}',
        )
        state = parse_qs(urlsplit(start['Location']).query)['state'][0]

        callback = self.client.get(
            reverse('api_google_callback'),
            {'code': 'authorization-code', 'state': state},
            HTTP_HOST='localhost:8000',
        )

        self.assertEqual(
            callback['Location'],
            f'http://localhost:8000{reverse("rentals:tenant_dashboard")}',
        )
        self.assertIn('_auth_user_id', self.client.session)

    @override_settings(
        GOOGLE_OAUTH_CLIENT_ID='',
        GOOGLE_OAUTH_CLIENT_SECRET='',
        GOOGLE_OAUTH_FRONTEND_URL='http://localhost:5173',
    )
    def test_django_google_setup_error_returns_to_login_page(self):
        login_url = reverse('rentals:login')

        response = self.client.get(
            '/api/auth/google/start/',
            HTTP_HOST='localhost:8000',
            HTTP_REFERER=f'http://localhost:8000{login_url}',
        )

        self.assertEqual(
            response['Location'],
            f'http://localhost:8000{login_url}?auth_error=google_not_configured',
        )

    def test_three_partial_payments_clear_balance(self):
        today = timezone.localdate()
        tenancy = Tenancy.objects.create(
            tenant=self.tenant, unit=self.unit, start_date=today,
            end_date=today.replace(year=today.year + 1),
            monthly_rent=Decimal('10000'), status='ACTIVE',
        )
        charge = RentCharge.objects.create(
            tenancy=tenancy, month=today.replace(day=1),
            amount=Decimal('10000'), due_date=today,
        )
        for index, amount in enumerate(('4000', '3000', '3000'), 1):
            Payment.objects.create(
                tenant=self.tenant, tenancy=tenancy, rent_charge=charge,
                amount=Decimal(amount), method='CASH',
                reference=f'reference-{index}-{today}',
                status='SUCCESS', paid_at=timezone.now(), recorded_by=self.landlord,
            )
        self.assertEqual(compute_outstanding_balance(tenancy), Decimal('0'))
