import base64
import hashlib
import html
import json
import logging
import secrets
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.text import slugify
from django.utils.crypto import get_random_string
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from rentals.notification_utils import send_email_to_address
from .media import uploaded_image_response
from .serializers import AccountProfileSerializer, RegistrationSerializer


logger = logging.getLogger(__name__)


class GoogleOAuthError(Exception):
    pass


def _account_payload(user, request=None):
    profile = getattr(user, 'profile', None)
    role = 'ADMIN' if user.is_staff else getattr(profile, 'role', 'TENANT')
    photo = getattr(profile, 'profile_photo', None)
    return {
        'id': user.pk,
        'username': user.username,
        'name': user.get_full_name() or user.username,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'email': user.email,
        'role': role,
        'phone': getattr(profile, 'phone', ''),
        'county': getattr(profile, 'county', ''),
        'email_verified': getattr(profile, 'email_verified', True),
        'profile_photo_url': request.build_absolute_uri(
            reverse('api_profile_photo'),
        ) if request and photo else '',
    }


@ensure_csrf_cookie
@require_GET
def csrf_token(request):
    return JsonResponse({'csrfToken': get_token(request)})


@csrf_protect
@require_POST
def login_view(request):
    try:
        payload = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'detail': 'Invalid JSON body.'}, status=400)
    identifier = payload.get('username', '').strip()
    password = payload.get('password', '')
    user = authenticate(request, username=identifier, password=password)
    if user is None:
        return JsonResponse({'detail': 'The username/email or password is incorrect.'}, status=400)
    login(request, user)
    return JsonResponse({'user': _account_payload(user, request)})


@csrf_protect
@require_POST
def logout_view(request):
    logout(request)
    return JsonResponse({'ok': True})


@api_view(['GET'])
@permission_classes([AllowAny])
def session_view(request):
    if not request.user.is_authenticated:
        return Response({'user': None})
    return Response({'user': _account_payload(request.user, request)})


@api_view(['GET', 'PATCH'])
@permission_classes([IsAuthenticated])
@parser_classes([JSONParser, FormParser, MultiPartParser])
def profile_view(request):
    verification_email_sent = None
    if request.method == 'PATCH':
        email_changed = (
            'email' in request.data
            and bool(str(request.data.get('email', '')).strip())
            and str(request.data.get('email', '')).strip().lower() != request.user.email.lower()
        )
        serializer = AccountProfileSerializer(
            request.user,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if email_changed and settings.EMAIL_VERIFICATION_REQUIRED:
            verification_email_sent = _send_verification_email(request.user, request)
    response = {'user': _account_payload(request.user, request)}
    if verification_email_sent is not None:
        response['email_verification_sent'] = verification_email_sent
    return Response(response)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def profile_photo_view(request):
    photo = request.user.profile.profile_photo
    if not photo:
        raise Http404('No profile photo is available.')
    return uploaded_image_response(photo)


@api_view(['POST'])
@permission_classes([AllowAny])
@csrf_protect
def register_view(request):
    serializer = RegistrationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = serializer.save()
    user.profile.email_verified = not settings.EMAIL_VERIFICATION_REQUIRED
    user.profile.save(update_fields=['email_verified'])
    email_sent = (
        _send_verification_email(user, request)
        if settings.EMAIL_VERIFICATION_REQUIRED
        else False
    )
    return Response(
        {
            'detail': (
                'Account created. You can sign in now. A verification email was also sent.'
                if email_sent
                else 'Account created. You can sign in now.'
            ),
            'email_sent': email_sent,
            'email_verification_required': False,
        },
        status=status.HTTP_201_CREATED,
    )


def _send_verification_email(user, request):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    verification_path = reverse('api_verify_email', args=(uid, token))
    verification_base_url = settings.EMAIL_VERIFICATION_BASE_URL
    verification_url = (
        f'{verification_base_url}{verification_path}'
        if verification_base_url
        else request.build_absolute_uri(verification_path)
    )
    display_name = user.get_full_name() or user.username
    safe_name = html.escape(display_name)
    safe_url = html.escape(verification_url, quote=True)
    return send_email_to_address(
        user.email,
        'Confirm your Rent Management System email',
        (
            f'Hello {display_name},\n\n'
            'Tap the link below to confirm that this email address belongs to you:\n'
            f'{verification_url}\n\n'
            'If you did not create this account, you can ignore this email.'
        ),
        context=f'email verification for user {user.pk}',
        html_body=(
            '<!doctype html><html><body style="margin:0;padding:32px 16px;'
            'background:#f4f6fa;font-family:Arial,sans-serif;color:#10213f">'
            '<div style="max-width:520px;margin:0 auto;padding:32px;background:#fff;'
            'border-radius:12px">'
            '<h1 style="font-size:24px;margin:0 0 20px">Confirm your email</h1>'
            f'<p style="font-size:16px;line-height:1.6">Hello {safe_name},</p>'
            '<p style="font-size:16px;line-height:1.6">Tap below to confirm that '
            'this email address belongs to you.</p>'
            f'<p style="margin:28px 0"><a href="{safe_url}" '
            'style="display:inline-block;padding:14px 24px;background:#0b1d3a;'
            'color:#fff;text-decoration:none;border-radius:7px;font-weight:bold">'
            "Yes, it's me</a></p>"
            '<p style="font-size:13px;line-height:1.6;color:#58657a">'
            'If the button does not work, copy this link into your browser:<br>'
            f'<a href="{safe_url}" style="color:#2457a7;word-break:break-all">'
            f'{safe_url}</a></p>'
            '<p style="font-size:13px;color:#58657a">If you did not create this '
            'account, you can ignore this email.</p></div></body></html>'
        ),
    )


@require_GET
def verify_email(request, uidb64, token):
    try:
        user_id = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.select_related('profile').get(pk=user_id)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    frontend_url = _google_frontend_url(request)
    if user is not None and default_token_generator.check_token(user, token):
        if not user.profile.email_verified:
            user.profile.email_verified = True
            user.profile.save(update_fields=['email_verified'])
        return redirect(f'{frontend_url}/?email_verified=success')
    return redirect(f'{frontend_url}/?email_verified=invalid')


@api_view(['POST'])
@permission_classes([AllowAny])
def resend_verification(request):
    email = str(request.data.get('email', '')).strip()
    user = User.objects.filter(
        Q(email__iexact=email) | Q(username__iexact=email),
    ).select_related('profile').first()
    if (
        settings.EMAIL_VERIFICATION_REQUIRED
        and user is not None
        and not user.profile.email_verified
    ):
        _send_verification_email(user, request)
    return Response({
        'detail': (
            'Email verification is temporarily disabled.'
            if not settings.EMAIL_VERIFICATION_REQUIRED
            else 'If that account needs verification, an email will be sent if delivery is available.'
        ),
    })


def _is_django_login_referer(request):
    referer = urllib.parse.urlsplit(request.headers.get('Referer', ''))
    request_origin = urllib.parse.urlsplit(request.build_absolute_uri('/'))
    login_path = reverse('rentals:login')
    return (
        referer.scheme in ('http', 'https')
        and referer.netloc.lower() == request_origin.netloc.lower()
        and referer.path.startswith(login_path)
    )


def _google_frontend_url(request):
    referer = urllib.parse.urlsplit(request.headers.get('Referer', ''))
    if _is_django_login_referer(request):
        request_origin = urllib.parse.urlsplit(request.build_absolute_uri('/'))
        return request_origin.scheme + '://' + request_origin.netloc

    try:
        referer_port = referer.port
    except ValueError:
        referer_port = None
    if (
        referer.scheme in ('http', 'https')
        and referer.hostname in ('localhost', '127.0.0.1')
        and referer_port == 5173
    ):
        return f'{referer.scheme}://{referer.netloc}'

    configured_url = settings.GOOGLE_OAUTH_FRONTEND_URL
    if configured_url:
        return configured_url.rstrip('/')
    if not settings.DEBUG:
        request_origin = urllib.parse.urlsplit(request.build_absolute_uri('/'))
        return request_origin.scheme + '://' + request_origin.netloc
    host = request.get_host().rsplit(':', 1)[0].strip('[]')
    return f'{request.scheme}://{host}:5173'


def _google_redirect_uri(request):
    configured_uri = settings.GOOGLE_OAUTH_REDIRECT_URI
    request_uri = request.build_absolute_uri(reverse('api_google_callback'))
    if configured_uri:
        configured_url = urllib.parse.urlsplit(configured_uri)
        request_url = urllib.parse.urlsplit(request_uri)
        local_hosts = ('localhost', '127.0.0.1')
        if configured_url.hostname not in local_hosts or request_url.hostname not in local_hosts:
            return configured_uri
        if (
            configured_url.scheme == request_url.scheme
            and configured_url.netloc.lower() == request_url.netloc.lower()
        ):
            return configured_uri
    return request_uri


def _google_redirect(frontend_url, *, error=None, django_frontend=False):
    if error:
        path = reverse('rentals:login') if django_frontend else '/'
        return redirect(
            f'{frontend_url}{path}?auth_error={urllib.parse.quote(error)}',
        )
    return redirect(f'{frontend_url}/?google=success')


@require_GET
def google_login_start(request):
    frontend_url = _google_frontend_url(request)
    django_frontend = _is_django_login_referer(request)
    client_id = settings.GOOGLE_OAUTH_CLIENT_ID
    client_secret = settings.GOOGLE_OAUTH_CLIENT_SECRET
    if not client_id or not client_secret:
        return _google_redirect(
            frontend_url,
            error='google_not_configured',
            django_frontend=django_frontend,
        )

    role = request.GET.get('role', 'TENANT')
    if role not in ('TENANT', 'LANDLORD'):
        role = 'TENANT'

    redirect_uri = _google_redirect_uri(request)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode('ascii')).digest(),
    ).decode('ascii').rstrip('=')
    request.session['google_oauth_state'] = state
    request.session['google_oauth_verifier'] = verifier
    request.session['google_oauth_role'] = role
    request.session['google_oauth_redirect_uri'] = redirect_uri
    request.session['google_oauth_frontend_url'] = frontend_url
    request.session['google_oauth_django_frontend'] = django_frontend
    request.session.save()

    query = urllib.parse.urlencode({
        'client_id': client_id,
        'redirect_uri': redirect_uri,
        'response_type': 'code',
        'scope': 'openid email profile',
        'state': state,
        'code_challenge': challenge,
        'code_challenge_method': 'S256',
        'prompt': 'select_account',
    })
    return redirect(f'https://accounts.google.com/o/oauth2/v2/auth?{query}')


def _google_request_json(url, *, data=None, access_token=None):
    headers = {'Accept': 'application/json'}
    request_data = None
    if data is not None:
        request_data = urllib.parse.urlencode(data).encode('utf-8')
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    if access_token:
        headers['Authorization'] = f'Bearer {access_token}'
    request = urllib.request.Request(url, data=request_data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode('utf-8'))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as error:
        logger.warning('Google OAuth request failed: %s', error)
        raise GoogleOAuthError from error


def _google_identity(code, redirect_uri, verifier):
    token_payload = _google_request_json(
        'https://oauth2.googleapis.com/token',
        data={
            'code': code,
            'client_id': settings.GOOGLE_OAUTH_CLIENT_ID,
            'client_secret': settings.GOOGLE_OAUTH_CLIENT_SECRET,
            'redirect_uri': redirect_uri,
            'grant_type': 'authorization_code',
            'code_verifier': verifier,
        },
    )
    access_token = token_payload.get('access_token')
    if not access_token:
        raise GoogleOAuthError
    identity = _google_request_json(
        'https://openidconnect.googleapis.com/v1/userinfo',
        access_token=access_token,
    )
    if not identity.get('sub') or not identity.get('email'):
        raise GoogleOAuthError
    if identity.get('email_verified') not in (True, 'true'):
        raise GoogleOAuthError('unverified_email')
    return identity


@transaction.atomic
def _get_or_create_google_user(identity, role):
    email = identity['email'].strip().lower()
    google_sub = identity['sub']
    user = User.objects.filter(profile__google_sub=google_sub).select_related('profile').first()
    if user is None:
        user = User.objects.filter(email__iexact=email).select_related('profile').first()
    if user is not None:
        if not user.is_active:
            raise GoogleOAuthError
        profile = user.profile
        if profile.google_sub and profile.google_sub != google_sub:
            raise GoogleOAuthError
        email_owner = User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists()
        if email_owner:
            raise GoogleOAuthError
        user.email = email
        user.first_name = identity.get('given_name', user.first_name)[:150]
        user.last_name = identity.get('family_name', user.last_name)[:150]
        user.save(update_fields=['email', 'first_name', 'last_name'])
    else:
        username_base = slugify(email.split('@', 1)[0])[:140] or 'google-user'
        username = username_base
        while User.objects.filter(username__iexact=username).exists():
            username = f'{username_base[:140]}-{get_random_string(6)}'
        user = User.objects.create_user(
            username=username,
            email=email,
            first_name=identity.get('given_name', '')[:150],
            last_name=identity.get('family_name', '')[:150],
            password=None,
        )
        profile = user.profile
        profile.role = role
    profile.google_sub = google_sub
    profile.email_verified = True
    profile.save(update_fields=['google_sub', 'role', 'email_verified'])
    return user


@require_GET
def google_login_callback(request):
    expected_state = request.session.pop('google_oauth_state', '')
    verifier = request.session.pop('google_oauth_verifier', '')
    role = request.session.pop('google_oauth_role', 'TENANT')
    redirect_uri = request.session.pop('google_oauth_redirect_uri', '')
    frontend_url = request.session.pop(
        'google_oauth_frontend_url',
        _google_frontend_url(request),
    )
    django_frontend = request.session.pop('google_oauth_django_frontend', False)

    returned_state = request.GET.get('state', '')
    if not expected_state or not secrets.compare_digest(expected_state, returned_state):
        logger.warning(
            'Google OAuth state validation failed; session state present: %s',
            bool(expected_state),
        )
        return _google_redirect(
            frontend_url,
            error='google_invalid_state',
            django_frontend=django_frontend,
        )
    if request.GET.get('error') == 'access_denied':
        return _google_redirect(
            frontend_url,
            error='google_denied',
            django_frontend=django_frontend,
        )
    code = request.GET.get('code')
    if not code or not verifier or not redirect_uri:
        return _google_redirect(
            frontend_url,
            error='google_failed',
            django_frontend=django_frontend,
        )
    try:
        identity = _google_identity(code, redirect_uri, verifier)
        user = _get_or_create_google_user(identity, role)
    except GoogleOAuthError as error:
        return _google_redirect(
            frontend_url,
            error='google_unverified_email' if str(error) == 'unverified_email' else 'google_failed',
            django_frontend=django_frontend,
        )
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    if django_frontend:
        if user.is_staff or user.is_superuser:
            target = reverse('staff_dashboard')
        elif getattr(getattr(user, 'profile', None), 'role', 'TENANT') in (
            'LANDLORD',
            'CARETAKER',
        ):
            target = reverse('rentals:landlord_dashboard')
        else:
            target = reverse('rentals:tenant_dashboard')
        return redirect(f'{frontend_url}{target}')
    return _google_redirect(frontend_url)
