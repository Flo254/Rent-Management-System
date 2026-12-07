# Rent Management System frontend

The React/Vite app is a client of the Django backend. It uses Django's `/api/` endpoints for properties, bookings, payments, dashboards, and account profiles.

## Structure

- `src/App.jsx` coordinates the current page, session, and backend data.
- `src/components/` contains reusable interface pieces such as the header, sidebar, profile avatar, property/stat cards, and profile form.
- `src/services/api.js` centralizes API requests, cookie credentials, and CSRF handling.

## Frontend and API

React/Vite is the canonical user interface and calls Django REST endpoints under `/api/`. `Backend/rentals/api/views.py` returns JSON from the same Django models and database used by `Backend/rentals/views.py`, which still renders legacy server-side pages. The Django admin and staff dashboard remain available for administration.

## Development

Run Django from `Backend` with `python manage.py runserver`, then run this app with `npm run dev`. The API URL defaults to `http://<current-hostname>:8000`; set `VITE_API_URL` when the backend is hosted elsewhere.

New password-based accounts must verify their email before signing in. Configure Django SMTP settings in `Backend/.env` for verification and notification emails. Google sign-in relies on Google-verified email addresses.

For local Google sign-in, register both `http://localhost:8000/api/auth/google/callback/` and `http://127.0.0.1:8000/api/auth/google/callback/` as authorized redirect URIs in Google Cloud. Leave `GOOGLE_OAUTH_REDIRECT_URI` and `GOOGLE_OAUTH_FRONTEND_URL` blank to derive them consistently from the host used to open the app. If set, the callback URI must match a URI registered in the OAuth client, and the frontend URL must match the running React app.

The React tenant payment form starts M-Pesa STK Push requests through Django's API and polls for the callback result. In a deployed environment, configure `MPESA_CALLBACK_URL` to a public HTTPS endpoint reachable by Safaricom; localhost callbacks cannot receive sandbox callbacks directly. Do not mark a payment as paid until the callback confirms success.

Profile and property photos are stored by Django under its configured media storage. The React app loads them through authenticated profile-photo and published-property image API routes, so it does not depend on Django's development-only `/media/` route. Production deployments should still use protected media storage or a configured media server for legacy Django pages.
