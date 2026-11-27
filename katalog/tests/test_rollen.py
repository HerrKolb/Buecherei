"""Tests der Anmeldung über Authentik-Header und der drei Rollen."""
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from katalog.models import Ausleihe, Buch, Profil

User = get_user_model()


def header(username, gruppen, name='Max Muster', email='max@example.de'):
    return {
        'HTTP_X_AUTHENTIK_USERNAME': username,
        'HTTP_X_AUTHENTIK_GROUPS': gruppen,
        'HTTP_X_AUTHENTIK_NAME': name,
        'HTTP_X_AUTHENTIK_EMAIL': email,
    }


ADMIN = header('anna', 'admin|familie', name='Anna Kolb')
FAMILIE = header('ben', 'familie', name='Ben Kolb')
GAST = header('gina', 'gast', name='Gina Gast')


class Basis(TestCase):
    def setUp(self):
        self.buch = Buch.objects.create(titel='Der Hobbit', autor='J. R. R. Tolkien',
                                        jahr=1937, genre='Fantasy', standort='Wohnzimmer')

    def get(self, name, h, *args, **kw):
        return self.client.get(reverse(name, args=args), **h, **kw)

    def post(self, name, h, *args, data=None):
        return self.client.post(reverse(name, args=args), data or {}, **h)


class AnmeldungTests(Basis):
    def test_ohne_header_403(self):
        r = self.client.get('/')
        self.assertEqual(r.status_code, 403)
        self.assertIn('Anmeldung über beikolbs.de erforderlich', r.content.decode())

    def test_fremde_gruppe_403_und_kein_benutzer_angelegt(self):
        r = self.client.get('/', **header('eve', 'irgendwas'))
        self.assertEqual(r.status_code, 403)
        self.assertFalse(User.objects.filter(username='eve').exists())

    def test_benutzer_wird_angelegt_und_abgeglichen(self):
        self.client.get('/', **ADMIN)
        u = User.objects.get(username='anna')
        self.assertEqual((u.first_name, u.last_name, u.email), ('Anna', 'Kolb', 'max@example.de'))
        self.assertTrue(u.is_staff and u.is_superuser)
        self.assertEqual(u.profil.rolle, Profil.ADMIN)

    def test_hoechste_rolle_gewinnt(self):
        self.client.get('/', **header('mix', 'gast|familie'))
        self.assertEqual(User.objects.get(username='mix').profil.rolle, Profil.MITGLIED)

    def test_rollenwechsel_admin_zu_gast_entzieht_rechte(self):
        self.client.get('/', **header('anna', 'admin'))
        self.client.get('/', **header('anna', 'gast'))
        u = User.objects.get(username='anna')
        self.assertFalse(u.is_staff or u.is_superuser)
        self.assertEqual(u.profil.rolle, Profil.LESER)
        self.assertEqual(self.post('buch_neu', header('anna', 'gast'),
                                   data={'titel': 'X'}).status_code, 403)

    def test_benutzerwechsel_in_derselben_sitzung(self):
        self.client.get('/', **ADMIN)
        r = self.client.get(reverse('buch_neu'), **GAST)
        self.assertEqual(r.status_code, 403)

    def test_header_weg_meldet_sitzung_ab(self):
        self.client.get('/', **ADMIN)
        self.assertEqual(self.client.get('/').status_code, 403)

    @override_settings(AUTHENTIK_READONLY_GROUPS=['besucher'])
    def test_gruppen_konfigurierbar(self):
        self.assertEqual(self.client.get('/', **GAST).status_code, 403)
        self.assertEqual(self.client.get('/', **header('bea', 'besucher')).status_code, 200)


class LeserTests(Basis):
    def test_liste_und_detail(self):
        r = self.get('buch_liste', GAST)
        self.assertContains(r, 'Der Hobbit')
        self.assertNotContains(r, reverse('buch_neu'))
        r = self.get('buch_detail', GAST, self.buch.pk)
        self.assertContains(r, 'Tolkien')
        self.assertNotContains(r, 'Bearbeiten')
        self.assertNotContains(r, 'Verleihen')
        self.assertNotContains(r, 'Löschen')

    def test_ausleihen_und_export_lesbar(self):
        self.assertEqual(self.get('ausleihen_liste', GAST).status_code, 200)
        self.assertEqual(self.get('csv_export', GAST).status_code, 200)

    def test_formularseiten_403(self):
        for name, args in [('buch_neu', ()), ('buch_bearbeiten', (self.buch.pk,)),
                           ('buch_loeschen', (self.buch.pk,)), ('csv_import', ())]:
            with self.subTest(name):
                self.assertEqual(self.get(name, GAST, *args).status_code, 403)

    def test_post_403(self):
        a = Ausleihe.objects.create(buch=self.buch, ausgeliehen_an='Oma')
        for name, args in [('buch_neu', ()), ('buch_bearbeiten', (self.buch.pk,)),
                           ('buch_loeschen', (self.buch.pk,)), ('ausleihen', (self.buch.pk,)),
                           ('zurueckgeben', (a.pk,)), ('csv_import', ())]:
            with self.subTest(name):
                self.assertEqual(self.post(name, GAST, *args, data={'titel': 'X'}).status_code, 403)
        self.assertEqual(Buch.objects.count(), 1)
        a.refresh_from_db()
        self.assertIsNone(a.zurueck_am)

    def test_kein_admin(self):
        self.get('buch_liste', GAST)
        self.assertFalse(User.objects.get(username='gina').is_staff)
        r = self.client.get('/admin/', **GAST)
        self.assertNotEqual(r.status_code, 200)


class FamilieTests(Basis):
    def test_anlegen(self):
        r = self.post('buch_neu', FAMILIE, data={'titel': 'Momo', 'autor': 'Michael Ende',
                                                 'isbn': '978-3-522-20210-1', 'sprache': 'Deutsch'})
        b = Buch.objects.get(titel='Momo')
        self.assertRedirects(r, reverse('buch_detail', args=[b.pk]), fetch_redirect_response=False)
        self.assertEqual(b.isbn, '9783522202101')
        self.assertEqual(b.angelegt_von.username, 'ben')

    def test_anlegen_mit_cover(self):
        import tempfile
        gif = (b'GIF89a\x01\x00\x01\x00\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,'
               b'\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x01\x00\x00')
        with tempfile.TemporaryDirectory() as tmp, self.settings(MEDIA_ROOT=tmp):
            self.post('buch_neu', FAMILIE, data={
                'titel': 'Mit Bild', 'cover': SimpleUploadedFile('c.gif', gif, 'image/gif')})
            self.assertTrue(Buch.objects.get(titel='Mit Bild').cover)

    def test_bearbeiten(self):
        self.assertEqual(self.get('buch_bearbeiten', FAMILIE, self.buch.pk).status_code, 200)
        self.post('buch_bearbeiten', FAMILIE, self.buch.pk,
                  data={'titel': 'Der kleine Hobbit', 'autor': 'Tolkien'})
        self.buch.refresh_from_db()
        self.assertEqual(self.buch.titel, 'Der kleine Hobbit')

    def test_loeschen_verboten(self):
        self.assertEqual(self.get('buch_loeschen', FAMILIE, self.buch.pk).status_code, 403)
        self.assertEqual(self.post('buch_loeschen', FAMILIE, self.buch.pk).status_code, 403)
        self.assertTrue(Buch.objects.filter(pk=self.buch.pk).exists())

    def test_detail_zeigt_bearbeiten_aber_nicht_loeschen(self):
        r = self.get('buch_detail', FAMILIE, self.buch.pk)
        self.assertContains(r, 'Bearbeiten')
        self.assertContains(r, 'Verleihen')
        self.assertNotContains(r, reverse('buch_loeschen', args=[self.buch.pk]))

    def test_verleihen_und_zurueck(self):
        self.post('ausleihen', FAMILIE, self.buch.pk,
                  data={'ausgeliehen_an': 'Oma', 'ausgeliehen_am': '2026-11-01'})
        a = self.buch.ausleihen.get()
        self.assertEqual(a.ausgeliehen_an, 'Oma')
        # zweites Verleihen geht nicht
        self.post('ausleihen', FAMILIE, self.buch.pk,
                  data={'ausgeliehen_an': 'Opa', 'ausgeliehen_am': '2026-11-02'})
        self.assertEqual(self.buch.ausleihen.count(), 1)
        self.post('zurueckgeben', FAMILIE, a.pk)
        a.refresh_from_db()
        self.assertIsNotNone(a.zurueck_am)
        # jetzt wieder verleihbar
        self.post('ausleihen', FAMILIE, self.buch.pk,
                  data={'ausgeliehen_an': 'Opa', 'ausgeliehen_am': '2026-11-20'})
        self.assertEqual(self.buch.ausleihen.count(), 2)

    def test_kein_admin_zugang(self):
        self.assertNotEqual(self.client.get('/admin/', **FAMILIE).status_code, 200)


class AdminTests(Basis):
    def test_loeschen(self):
        self.assertEqual(self.get('buch_loeschen', ADMIN, self.buch.pk).status_code, 200)
        r = self.post('buch_loeschen', ADMIN, self.buch.pk)
        self.assertRedirects(r, reverse('buch_liste'), fetch_redirect_response=False)
        self.assertFalse(Buch.objects.exists())

    def test_django_admin(self):
        self.assertEqual(self.client.get('/admin/', **ADMIN).status_code, 200)
        self.assertEqual(self.client.get('/admin/katalog/buch/', **ADMIN).status_code, 200)
