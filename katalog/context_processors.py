from django.conf import settings

from .rechte import darf_bearbeiten, ist_admin, rolle


def auth_mode(request):
    """Stellt Anmeldemodus und Abmelde-Adresse für die Templates bereit."""
    return {
        'auth_mode': settings.AUTH_MODE,
        'logout_url_external': settings.LOGOUT_URL_EXTERNAL,
    }


def rechte(request):
    """{{ darf_bearbeiten }}, {{ ist_admin }} und {{ rolle }} in allen Templates."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return {'darf_bearbeiten': False, 'ist_admin': False, 'rolle': None}
    return {
        'darf_bearbeiten': darf_bearbeiten(user),
        'ist_admin': ist_admin(user),
        'rolle': rolle(user),
    }
