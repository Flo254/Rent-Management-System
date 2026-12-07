"""
Custom authentication backend that lets a single login form accept
EITHER a username OR an email address as the identifier.

Django picks this up automatically because it is listed first in
settings.AUTHENTICATION_BACKENDS:

    AUTHENTICATION_BACKENDS = [
        'rentals.backends.EmailOrUsernameBackend',
        'django.contrib.auth.backends.ModelBackend',
    ]

Design notes
------------
* The lookup uses `iexact` so "John@Example.com" matches
  "john@example.com" and "JOHN" matches "john".
* On a miss, we run the password hasher once anyway. This keeps
  response time constant and prevents an attacker from discovering
  which emails or usernames are registered by timing the response.
  (This mirrors Django's own ModelBackend behaviour.)
* If two users somehow share an email (shouldn't happen, but the
  default User model does not enforce uniqueness on email), we
  fall back to the lowest-id match so behaviour is deterministic.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q

UserModel = get_user_model()


class EmailOrUsernameBackend(ModelBackend):
    """Authenticate with username OR email (case-insensitive)."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        # Django passes the identifier in `username`, even when the form
        # field is labelled "Username or Email". Honour kwargs fallback too.
        if username is None:
            username = kwargs.get(UserModel.USERNAME_FIELD)

        if username is None or password is None:
            return None

        try:
            user = UserModel.objects.get(
                Q(username__iexact=username) | Q(email__iexact=username)
            )
        except UserModel.DoesNotExist:
            # Constant-time response — do the hash work even on a miss.
            UserModel().set_password(password)
            return None
        except UserModel.MultipleObjectsReturned:
            # Defensive: pick the lowest-id match for determinism.
            user = (
                UserModel.objects
                .filter(Q(username__iexact=username) | Q(email__iexact=username))
                .order_by('id')
                .first()
            )
            if user is None:
                return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user

        return None