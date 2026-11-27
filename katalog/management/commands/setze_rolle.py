"""Nur für die lokale Entwicklung (AUTH_MODE=local): Rolle eines Benutzers setzen.

    python manage.py setze_rolle <benutzername> admin|mitglied|leser
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from katalog.models import Profil


class Command(BaseCommand):
    help = 'Rolle (admin, mitglied, leser) eines Benutzers setzen'

    def add_arguments(self, parser):
        parser.add_argument('username')
        parser.add_argument('rolle', choices=[r for r, _ in Profil.ROLLEN])

    def handle(self, username, rolle, **options):
        try:
            user = get_user_model().objects.get(username=username)
        except get_user_model().DoesNotExist:
            raise CommandError(f'Benutzer {username} gibt es nicht.')
        Profil.objects.update_or_create(user=user, defaults={'rolle': rolle})
        user.is_staff = user.is_superuser = rolle == Profil.ADMIN
        user.save(update_fields=['is_staff', 'is_superuser'])
        self.stdout.write(self.style.SUCCESS(f'{username}: {rolle}'))
