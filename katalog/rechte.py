"""Rollen-Abfragen und Decorators für die Views."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import Profil


def rolle(user):
    """'admin', 'mitglied', 'leser' oder None (nicht angemeldet)."""
    if not user.is_authenticated:
        return None
    cached = getattr(user, '_rolle_cache', None)
    if cached:
        return cached
    if user.is_superuser:
        r = Profil.ADMIN
    else:
        try:
            r = user.profil.rolle
        except Profil.DoesNotExist:
            r = Profil.LESER  # sicherer Standard (nur lokale Entwicklung relevant)
    user._rolle_cache = r
    return r


def darf_bearbeiten(user):
    return rolle(user) in (Profil.ADMIN, Profil.MITGLIED)


def ist_admin(user):
    return rolle(user) == Profil.ADMIN


def _rolle_erforderlich(pruefung):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            if not pruefung(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


lesen_erforderlich = login_required
schreibrecht_erforderlich = _rolle_erforderlich(darf_bearbeiten)
admin_erforderlich = _rolle_erforderlich(ist_admin)
