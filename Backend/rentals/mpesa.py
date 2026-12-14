import base64
import os
import re
import uuid
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone


DEFAULT_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Accept': 'application/json',
}


def _http_session():
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=0.6,
        status_forcelist=[502, 503, 504],
        allowed_methods=['GET', 'POST'],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount('https://', adapter)
    session.headers.update(DEFAULT_HEADERS)
    return session


class MpesaAPIError(requests.HTTPError):
    """A Daraja HTTP error with the provider's safe, human-readable response."""


def _raise_for_provider_error(response):
    if response.ok:
        return
    try:
        body = response.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    detail = body.get('errorMessage') or body.get('ResponseDescription') or body.get('message')
    code = body.get('errorCode') or body.get('ResponseCode')
    if not detail:
        detail = response.reason or 'Request rejected'
    code_text = f' ({code})' if code else ''
    raise MpesaAPIError(
        f"Safaricom rejected the request (HTTP {response.status_code}{code_text}): {detail}",
        response=response,
    )


def _provider_json(response):
    _raise_for_provider_error(response)
    try:
        body = response.json()
    except ValueError as exc:
        raise MpesaAPIError('Safaricom returned an invalid response body.', response=response) from exc
    if not isinstance(body, dict):
        raise MpesaAPIError('Safaricom returned an invalid response body.', response=response)
    code = body.get('ResponseCode')
    if code is not None and str(code) != '0':
        message = body.get('ResponseDescription') or body.get('errorMessage') or 'Request rejected'
        raise MpesaAPIError(f'Safaricom rejected the request ({code}): {message}', response=response)
    return body


def normalize_phone(value):
    digits = re.sub(r'\D', '', str(value))
    if digits.startswith('0') and len(digits) == 10:
        digits = f'254{digits[1:]}'
    elif len(digits) == 9 and digits[0] in ('1', '7'):
        digits = f'254{digits}'
    if not re.fullmatch(r'254[17]\d{8}', digits):
        raise ValueError('Enter a valid Kenyan mobile number, such as 0712345678.')
    return digits


def get_callback_url(request, route):
    callback_url = settings.MPESA_CALLBACK_URL or request.build_absolute_uri(route)
    parsed_url = urlsplit(callback_url)
    host = (parsed_url.hostname or '').lower()
    if (
        parsed_url.scheme != 'https'
        or not host
        or host in ('localhost', '127.0.0.1', '::1', 'testserver')
        or host.endswith(('.localhost', '.local'))
    ):
        raise ImproperlyConfigured(
            'Set MPESA_CALLBACK_URL to a public HTTPS endpoint reachable by Safaricom.'
        )
    return callback_url


def _require_mpesa_settings(*names):
    missing = [
        name
        for name in names
        if not str(getattr(settings, name, '') or '').strip()
    ]
    if missing:
        raise ImproperlyConfigured(
            f"Missing M-Pesa configuration: {', '.join(missing)}. "
            'Set these values in the environment.'
        )


def get_access_token():
    _require_mpesa_settings('MPESA_CONSUMER_KEY', 'MPESA_CONSUMER_SECRET')
    environment = getattr(settings, 'MPESA_ENVIRONMENT', 'sandbox').strip().lower()
    if environment not in ('sandbox', 'production'):
        raise ImproperlyConfigured('MPESA_ENVIRONMENT must be sandbox or production.')
    base_url = (
        'https://sandbox.safaricom.co.ke'
        if environment == 'sandbox'
        else 'https://api.safaricom.co.ke'
    )
    credentials = base64.b64encode(
        f"{settings.MPESA_CONSUMER_KEY}:{settings.MPESA_CONSUMER_SECRET}".encode()
    ).decode()
    session = _http_session()
    response = session.get(
        f"{base_url}/oauth/v1/generate?grant_type=client_credentials",
        headers={'Authorization': f'Basic {credentials}'},
        timeout=25,
    )
    return _provider_json(response)['access_token'], base_url


def stk_push(phone, amount, account_reference, callback_url):
    if os.getenv('MPESA_SIMULATE', 'False').lower() in ('1', 'true', 'yes'):
        return {
            'MerchantRequestID': f"SIM-{uuid.uuid4().hex[:12].upper()}",
            'CheckoutRequestID': f"ws_CO_SIM_{uuid.uuid4().hex[:16]}",
            'ResponseCode': '0',
            'ResponseDescription': 'Success. Request accepted for processing',
            'CustomerMessage': 'Success. Request accepted for processing',
        }

    _require_mpesa_settings(
        'MPESA_CONSUMER_KEY',
        'MPESA_CONSUMER_SECRET',
        'MPESA_PASSKEY',
        'MPESA_SHORTCODE',
    )
    token, base_url = get_access_token()
    timestamp = timezone.localtime().strftime('%Y%m%d%H%M%S')
    passkey = settings.MPESA_PASSKEY
    password = base64.b64encode(
        f"{settings.MPESA_SHORTCODE}{passkey}{timestamp}".encode()
    ).decode()
    shortcode_type = getattr(settings, 'MPESA_SHORTCODE_TYPE', 'paybill').strip().lower()
    if shortcode_type == 'paybill':
        transaction_type = 'CustomerPayBillOnline'
        party_b = settings.MPESA_SHORTCODE
    elif shortcode_type == 'buygoods':
        _require_mpesa_settings('MPESA_EXPRESS_SHORTCODE')
        transaction_type = 'CustomerBuyGoodsOnline'
        party_b = settings.MPESA_EXPRESS_SHORTCODE or settings.MPESA_SHORTCODE
    else:
        raise ImproperlyConfigured('MPESA_SHORTCODE_TYPE must be paybill or buygoods.')

    payload = {
        'BusinessShortCode': settings.MPESA_SHORTCODE,
        'Password': password,
        'Timestamp': timestamp,
        'TransactionType': transaction_type,
        'Amount': int(amount),
        'PartyA': phone,
        'PartyB': party_b,
        'PhoneNumber': phone,
        'CallBackURL': callback_url,
        'AccountReference': account_reference,
        'TransactionDesc': 'Rent payment',
    }
    session = _http_session()
    response = session.post(
        f"{base_url}/mpesa/stkpush/v1/processrequest",
        json=payload,
        headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
        timeout=25,
    )
    return _provider_json(response)

def stk_query(checkout_request_id):
    _require_mpesa_settings(
        'MPESA_CONSUMER_KEY',
        'MPESA_CONSUMER_SECRET',
        'MPESA_PASSKEY',
        'MPESA_SHORTCODE',
    )
    token, base_url = get_access_token()
    timestamp = timezone.localtime().strftime('%Y%m%d%H%M%S')
    password = base64.b64encode(
        f"{settings.MPESA_SHORTCODE}{settings.MPESA_PASSKEY}{timestamp}".encode()
    ).decode()

    payload = {
        'BusinessShortCode': settings.MPESA_SHORTCODE,
        'Password': password,
        'Timestamp': timestamp,
        'CheckoutRequestID': checkout_request_id,
    }
    session = _http_session()
    response = session.post(
        f"{base_url}/mpesa/stkpushquery/v1/query",
        json=payload,
        headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
        timeout=20,
    )
    return response.json()
