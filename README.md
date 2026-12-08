# Rent Management System
https://rent-management-system-48st.onrender.com
A rental management platform with a React/Vite user interface and a Django backend. The backend owns the application data, authentication, business rules, server-rendered pages, and REST API. The React app uses that API; it is a separate frontend, not a Django template bundle.

## Project layout

```text
Backend/
  config/                 Django settings, root URLs, and WSGI entry point
  rentals/                Rental models, views, permissions, and migrations
    api/                  REST API, serializers, authentication, and media
    templates/            Django public pages and tenant/landlord dashboards
  static/                 Source CSS, JavaScript, and static images
  staticfiles/            Generated output from collectstatic; do not edit
  media/                  Local uploaded photos and documents
  manage.py
  requirements.txt
  .env.example
  Procfile
Frontend/
  src/
    components/           Reusable React interface components
    services/api.js       API base URL, session cookies, CSRF, and JSON errors
    App.jsx               Application state and page-level workflows
  public/
  package.json
  vite.config.js
```

`Backend/.env` contains local secrets and is ignored by Git. Never commit it. The committed `Backend/.env.example` lists supported configuration names without credentials.

## Main capabilities

- Public rental search, property details, listing photos, and viewing requests.
- Tenant accounts, email verification, rental statements, rent payments, maintenance requests, service-provider requests, and notifications.
- Landlord/caretaker property and unit management, tenant/tenancy management, booking responses, rent charges, payment records, deposits, and maintenance tracking.
- Role-specific dashboards for tenants, landlords/caretakers, and platform staff.
- Django session authentication shared by the React API client and Django pages.
- Google OAuth sign-in, email verification, property/profile image uploads, and Safaricom Daraja M-Pesa STK Push integration.

## Applications and local URLs

| Service | Local URL | Purpose |
| --- | --- | --- |
| React/Vite | `http://127.0.0.1:5173/` | React application |
| Django pages | `http://127.0.0.1:8000/rentals/` | Django public pages and role dashboards |
| REST API | `http://127.0.0.1:8000/api/` | JSON API consumed by React |
| Staff dashboard | `http://127.0.0.1:8000/staff/dashboard/` | Platform operations |
| Django admin | `http://127.0.0.1:8000/admin/` | Django model administration |

The backend root `/` redirects to the Django homepage. The React app and Django pages can both be used; they are separate interfaces backed by the same Django models and database.

## Local setup on Windows

### 1. Configure and run Django

Open PowerShell in the project root:

```powershell
Set-Location .\Backend
py -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Generate a Django secret key:

```powershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Put the generated value in `DJANGO_SECRET_KEY` in `Backend/.env`. Configure `DJANGO_ALLOWED_HOSTS` for the hosts you will use. Leave `DATABASE_URL` blank for the default local SQLite database. For PostgreSQL, supply a valid `DATABASE_URL` connection string.

Apply migrations, optionally create an administrator, and start Django:

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py check
python manage.py runserver 127.0.0.1:8000
```

### 2. Run React/Vite

Open a second PowerShell terminal:

```powershell
Set-Location .\Frontend
npm ci
npm run dev -- --host 127.0.0.1
```

By default, the React API client uses the same hostname as the Vite page and port `8000`. Set `VITE_API_URL` to the backend origin if the backend is elsewhere, for example `http://127.0.0.1:8000`. Keep the hostname consistent between frontend and backend during local sign-in and OAuth (for example, use `127.0.0.1` for both).

## Configuration

Copy `Backend/.env.example` to `Backend/.env`. The settings module reads that file at startup. Set values appropriate for your environment; do not place real secrets in documentation or source control.

| Variable | Purpose |
| --- | --- |
| `DJANGO_SECRET_KEY` | Required Django signing key. Generate a unique value for each environment. |
| `DJANGO_DEBUG` | Django debug mode; keep `False` in production. |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated backend hostnames. |
| `DJANGO_CORS_ALLOWED_ORIGINS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | Comma-separated exact frontend origins, including `https://` and no trailing slash. |
| `DJANGO_SESSION_COOKIE_SAMESITE`, `DJANGO_SESSION_COOKIE_SECURE`, `DJANGO_CSRF_COOKIE_SAMESITE`, `DJANGO_CSRF_COOKIE_SECURE` | For separate frontend/API HTTPS sites, use `None` for both SameSite values and `True` for both Secure values. |
| `DATABASE_URL` | Database connection URL. Blank uses `Backend/db.sqlite3`; PostgreSQL is supported. |
| `DJANGO_EMAIL_BACKEND` | Email backend. Use SMTP for delivery; use Django's console backend for local-only testing. |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL` | SMTP server settings. |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`, `EMAIL_TIMEOUT` | SMTP account, sender, and timeout settings. Use an email-provider app password where required. |
| `EMAIL_VERIFICATION_BASE_URL` | Optional public Django backend origin for verification links (for example, `https://api.example.com`). Set this in production so links do not use an internal or local hostname. |
| `EMAIL_VERIFICATION_REQUIRED` | Set `False` to temporarily allow sign-in and dashboard access without verification; set `True` to require email verification. |
| `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` | Google OAuth web client credentials. |
| `GOOGLE_OAUTH_REDIRECT_URI` | Optional explicit callback URL. It must exactly match a redirect URI registered with Google. |
| `GOOGLE_OAUTH_FRONTEND_URL` | Public React site URL used after Google sign-in and email verification (for example, `https://rent.example.com`). |
| `MPESA_ENVIRONMENT` | `sandbox` or `production`. |
| `MPESA_CONSUMER_KEY`, `MPESA_CONSUMER_SECRET`, `MPESA_PASSKEY` | Safaricom Daraja credentials. |
| `MPESA_SHORTCODE`, `MPESA_EXPRESS_SHORTCODE`, `MPESA_SHORTCODE_TYPE` | Paybill/till configuration for STK Push. |
| `MPESA_CALLBACK_URL` | Optional callback URL. Production callbacks must be public HTTPS endpoints reachable by Safaricom. |
| `RENT_REMINDER_CRON_SECRET` | Secret for the authenticated month-end rent reminder endpoint. |
| `VITE_API_URL` | Optional React environment variable overriding the default Django API origin. |

### Email and Google sign-in

Email verification is temporarily disabled by default so dashboard functionality can be tested. Set `EMAIL_VERIFICATION_REQUIRED=True` to require email verification; in that mode, configure SMTP and a public `EMAIL_VERIFICATION_BASE_URL`. Development can use Django's console email backend, which prints messages to the server terminal instead of delivering them.

Google sign-in requires a Google OAuth web application. Register the callback URL used by the app, such as `http://localhost:8000/api/auth/google/callback/` or `http://127.0.0.1:8000/api/auth/google/callback/`. If both local hostnames are used, register both. An explicitly configured `GOOGLE_OAUTH_REDIRECT_URI` must match the Google console entry exactly. The Google account must provide a verified email address.

### M-Pesa

The integration creates an STK Push request, stores its transaction state, processes Safaricom's callback, and exposes a status endpoint for the UI to poll. Start with Daraja sandbox credentials. A local `localhost` callback is not reachable by Safaricom; use a public HTTPS callback URL for sandbox callback testing and production. A payment should only be treated as successful after the callback confirms it.

## Frontend/backend integration

`Frontend/src/services/api.js` is the shared API client. It:

- Uses `VITE_API_URL`, or defaults to `http://<frontend-hostname>:8000`.
- Sends Django session cookies with requests (`credentials: include`).
- Gets a CSRF cookie and sends `X-CSRFToken` on state-changing requests.
- Parses JSON responses and reports API errors to the interface.

Django REST Framework uses session authentication and requires authentication by default. Local CORS and CSRF trusted origins include `localhost:5173` and `127.0.0.1:5173`. For a deployed frontend, configure the production frontend origin in Django's CORS and CSRF settings.

### API route groups

All API routes start with `/api/`.

| Route group | Examples | Purpose |
| --- | --- | --- |
| Authentication | `/api/auth/session/`, `/api/auth/login/`, `/api/auth/register/`, `/api/auth/google/start/` | Session, registration, verification, Google OAuth, and profile |
| Properties and images | `/api/properties/`, `/api/property-images/`, `/api/properties/<id>/images/<image-id>/` | Search/manage listings and serve listing photos |
| Rentals | `/api/units/`, `/api/tenancies/`, `/api/landlord/tenants/` | Units, tenancies, and landlord tenant data |
| Bookings | `/api/bookings/` | Request viewings and manage booking status |
| Payments | `/api/payments/`, `/api/payments/record/`, `/api/payments/mpesa/initiate/` | Payment records and M-Pesa transactions |
| Rent and deposits | `/api/rent-charges/`, `/api/deposits/` | Rent charge and deposit ledger operations |
| Property care | `/api/maintenance/`, `/api/service-providers/` | Maintenance requests and service-provider directory |
| Notifications | `/api/notifications/`, `/api/notifications/<id>/read/`, `/api/cron/month-end-rent-reminders/` | Tenant reminders, list and mark notifications read |
| Dashboard | `/api/dashboard/` | Role-scoped dashboard summary |

The complete route definitions are in `Backend/rentals/api/urls.py`; role-based HTML routes are in `Backend/rentals/urls.py`.

### Month-end rent reminders

Schedule `python manage.py send_month_end_rent_reminders` to run once on the last day of each month using the backend host's scheduler. The command skips other days and avoids sending the same reminder twice. Alternatively, a scheduler can call `GET /api/cron/month-end-rent-reminders/` with `Authorization: Bearer <RENT_REMINDER_CRON_SECRET>`. Set a long random secret in the backend environment. Each reminder appears in the tenant's notifications and is emailed when the configured email backend can deliver it.

## Roles and data

- **Tenant:** requests property viewings, views statements and payments, submits maintenance requests, and receives notifications.
- **Landlord:** manages their own properties, units, tenants, bookings, rent, deposits, and service providers.
- **Caretaker:** uses the landlord workspace for property operations where permitted.
- **Platform staff/admin:** accesses the operations dashboard and Django admin, subject to Django staff permissions.

Rental data is stored in Django models. The main records are `UserProfile`, `Property`, `Unit`, `PropertyImage`, `PropertyPolicy`, `Tenancy`, `Booking`, `RentCharge`, `Payment`, `MpesaTransaction`, `DepositTransaction`, `MaintenanceRequest`, `ServiceProvider`, and `Notification`. A Django `UserProfile` extends each Django user with a role, contact details, email verification status, and an optional profile photo.

Tenancies link tenants to units and define rental dates and monthly rent. Rent charges and payments are separate records so balances and payment history can be tracked. Property images and profile photos use Django's configured media storage. Locally, uploaded files are stored under `Backend/media/`; production deployments need persistent, appropriately protected media storage.

## Static files and production notes

Django uses WhiteNoise with compressed manifest static files. After changing backend CSS, JavaScript, or static images, rebuild the collected assets:

```powershell
Set-Location .\Backend
.\venv\Scripts\python.exe manage.py collectstatic --noinput
```

The backend `Procfile` runs `gunicorn config.wsgi:application --bind 0.0.0.0:$PORT`. A production deployment must provide environment variables, migrate its database, collect static files, and configure persistent media storage. Build the React app with `npm run build`; Vite outputs the static site to `Frontend/dist/`. Configure the static host to use the production Django API URL and allow that frontend origin in Django.

## Tests and checks

Run backend checks from `Backend`:

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

Run frontend lint and production build from `Frontend`:

```powershell
npm run lint
npm run build
```

The Django test suite covers role-based access, dashboards, authentication and email verification, API behavior, property/media handling, and payment workflows. The frontend package currently defines lint/build scripts but no separate JavaScript test script.

## Useful source files

- `Backend/config/settings.py` — environment, database, CORS/CSRF, email, OAuth, and M-Pesa settings.
- `Backend/config/urls.py` — root, admin, staff dashboard, Django pages, and API route mounting.
- `Backend/rentals/models.py` — rental and account data model.
- `Backend/rentals/views.py` — Django-rendered pages and business workflows.
- `Backend/rentals/api/urls.py` and `Backend/rentals/api/views.py` — REST API routes and handlers.
- `Backend/rentals/api/auth.py` — API session auth, verification email, profile, and Google OAuth.
- `Backend/rentals/mpesa.py` — Daraja token and STK Push requests.
- `Frontend/src/App.jsx` — React application state and role-specific workflows.
- `Frontend/src/services/api.js` — API requests, CSRF, and session cookies.
- `Frontend/src/components/` — reusable React components.
