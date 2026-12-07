"""
Role-based access-control decorators.

These wrap Django's @login_required and additionally check the
logged-in user's UserProfile.role. If the role does not match,
the user is redirected to their own dashboard with an error
message — never shown a 403 screen, never leaked data.

Usage:
    from .permissions import landlord_required, tenant_required

    @landlord_required
    def my_view(request):
        ...
"""

from functools import wraps
from django.contrib import messages
from django.shortcuts import redirect
from django.contrib.auth.decorators import login_required


def _get_role(user):
    """Safely get a user's role. Returns 'TENANT' if profile missing."""
    try:
        return user.profile.role
    except Exception:
        return 'TENANT'


def _redirect_to_own_dashboard(user):
    """Send the user to the correct dashboard for their role."""
    if user.is_staff or user.is_superuser:
        return redirect('staff_dashboard')
    role = _get_role(user)
    if role in ('LANDLORD', 'CARETAKER'):
        return redirect('rentals:landlord_dashboard')
    return redirect('rentals:tenant_dashboard')


def role_required(*allowed_roles):
    """
    Generic decorator factory. Allows access only to users whose
    profile.role is one of `allowed_roles`.

    Superusers always pass.

    Example:
        @role_required('LANDLORD', 'CARETAKER')
        def manage_units(request):
            ...
    """
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def _wrapped(request, *args, **kwargs):
            if request.user.is_superuser:
                return view_func(request, *args, **kwargs)

            role = _get_role(request.user)
            if role in allowed_roles:
                return view_func(request, *args, **kwargs)

            messages.error(
                request,
                'You do not have permission to access that page.',
            )
            return _redirect_to_own_dashboard(request.user)

        return _wrapped
    return decorator


# Convenience decorators built on top of role_required

landlord_required = role_required('LANDLORD')
tenant_required = role_required('TENANT')
admin_required = role_required('ADMIN')
caretaker_required = role_required('CARETAKER')
landlord_or_caretaker_required = role_required('LANDLORD', 'CARETAKER')