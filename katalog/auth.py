"""
Anmeldung über Authentik (Forward-Auth hinter Caddy).

Caddy fragt bei jeder Anfrage Authentik, ob der Besucher angemeldet ist, und
reicht Benutzername, Name, E-Mail und Gruppen als Header an die App weiter:

    X-Authentik-Username, X-Authentik-Name, X-Authentik-Email, X-Authentik-Groups

Diese Header dürfen ausschließlich von Caddy kommen. Deshalb:
  * die App veröffentlicht keinen Port, sondern ist nur im Docker-Netz
    "proxy" erreichbar,
  * Caddy entfernt eventuell vom Browser mitgeschickte X-Authentik-Header,
    bevor es die echten von Authentik einsetzt.

Rollen (höchste gewinnt):
  * Gruppe aus AUTHENTIK_ADMIN_GROUPS    -> 'admin', zusätzlich
    is_staff/is_superuser (Zugang zu /admin/)
  * Gruppe aus AUTHENTIK_ALLOWED_GROUPS  -> 'mitglied' (anlegen, bearbeiten, verleihen)
  * Gruppe aus AUTHENTIK_READONLY_GROUPS -> 'leser' (nur lesen; jede Anfrage
    außer GET/HEAD/OPTIONS wird mit 403 abgelehnt)
  * keine dieser Gruppen                 -> 403

Hinweis Django 5: RemoteUserMiddleware.__call__ wertet den Rückgabewert von
process_request() nicht mehr aus. Deshalb prüft diese Klasse in __call__.
"""
from django.conf import settings
from django.contrib.auth.backends import RemoteUserBackend
from django.contrib.auth.middleware import RemoteUserMiddleware
from django.http import HttpResponseForbidden

from .models import Profil

HEADER_USERNAME = 'HTTP_X_AUTHENTIK_USERNAME'
HEADER_NAME = 'HTTP_X_AUTHENTIK_NAME'
HEADER_EMAIL = 'HTTP_X_AUTHENTIK_EMAIL'
HEADER_GROUPS = 'HTTP_X_AUTHENTIK_GROUPS'

SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}


def _groups(request):
    raw = request.META.get(HEADER_GROUPS, '')
    return {g.strip() for g in raw.split('|') if g.strip()}


def rolle_aus_gruppen(groups):
    """Höchste Rolle zu den Authentik-Gruppen, oder None (= kein Zugriff)."""
    if groups & set(settings.AUTHENTIK_ADMIN_GROUPS):
        return Profil.ADMIN
    if groups & set(settings.AUTHENTIK_ALLOWED_GROUPS):
        return Profil.MITGLIED
    if groups & set(settings.AUTHENTIK_READONLY_GROUPS):
        return Profil.LESER
    return None


class AuthentikBackend(RemoteUserBackend):
    """Legt unbekannte Benutzer beim ersten Besuch automatisch an."""
    create_unknown_user = True


class AuthentikHeaderMiddleware(RemoteUserMiddleware):
    header = HEADER_USERNAME
    sync_capable = True
    async_capable = False  # gunicorn/WSGI, nur synchron

    def __call__(self, request):
        response = self.pruefen(request)
        if response is not None:
            return response
        return self.get_response(request)

    def pruefen(self, request):
        if not request.META.get(self.header):
            # Ohne Header kein Zugriff – passiert nur, wenn die App
            # an Caddy/Authentik vorbei aufgerufen wird.
            self.process_request(request)  # meldet eine alte Sitzung ab
            return HttpResponseForbidden('Anmeldung über beikolbs.de erforderlich.')

        # Gruppen prüfen, bevor ein Benutzer angelegt wird
        rolle = rolle_aus_gruppen(_groups(request))
        if rolle is None:
            return HttpResponseForbidden('Kein Zugriff auf die Bücher.')

        # Sicherheitsnetz: Leser dürfen nichts verändern
        if rolle == Profil.LESER and request.method not in SAFE_METHODS:
            return HttpResponseForbidden('Nur Lesezugriff.')

        self.process_request(request)
        if not request.user.is_authenticated:
            return HttpResponseForbidden('Anmeldung fehlgeschlagen.')

        self._sync_user(request, request.user, rolle)
        return None

    @staticmethod
    def _sync_user(request, user, rolle):
        """Name, E-Mail und Rolle bei jeder Anfrage mit Authentik abgleichen."""
        is_admin = rolle == Profil.ADMIN
        changed = []
        name = request.META.get(HEADER_NAME, '').strip()
        email = request.META.get(HEADER_EMAIL, '').strip()
        if name:
            first, _, last = name.partition(' ')
            if user.first_name != first:
                user.first_name = first
                changed.append('first_name')
            if user.last_name != last:
                user.last_name = last
                changed.append('last_name')
        if email and user.email != email:
            user.email = email
            changed.append('email')
        if user.is_staff != is_admin:
            user.is_staff = is_admin
            changed.append('is_staff')
        if user.is_superuser != is_admin:
            user.is_superuser = is_admin
            changed.append('is_superuser')
        if changed:
            user.save(update_fields=changed)

        profil, _ = Profil.objects.get_or_create(user=user, defaults={'rolle': rolle})
        if profil.rolle != rolle:
            profil.rolle = rolle
            profil.save(update_fields=['rolle'])
        user._rolle_cache = rolle
