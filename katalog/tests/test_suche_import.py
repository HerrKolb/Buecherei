from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from katalog.models import Ausleihe, Buch
from .test_rollen import FAMILIE, GAST, Basis


class SucheTests(Basis):
    def setUp(self):
        super().setUp()
        Buch.objects.create(titel='Momo', autor='Michael Ende', jahr=1973, genre='Kinderbuch',
                            standort='Kinderzimmer', schlagwoerter='Zeit, Graue Herren')
        Buch.objects.create(titel='Die unendliche Geschichte', autor='Michael Ende', jahr=1979,
                            genre='Fantasy', sprache='Deutsch')
        Buch.objects.create(titel='The Hobbit', autor='Tolkien', jahr=1937, sprache='Englisch')

    def titel(self, **params):
        r = self.client.get(reverse('buch_liste'), params, **GAST)
        return [b.titel for b in r.context['seite'].object_list]

    def test_freitext_ueber_mehrere_felder(self):
        self.assertEqual(self.titel(q='ende fantasy'), ['Die unendliche Geschichte'])
        self.assertEqual(self.titel(q='graue herren'), ['Momo'])
        self.assertEqual(sorted(self.titel(q='hobbit')), ['Der Hobbit', 'The Hobbit'])

    def test_filter(self):
        self.assertEqual(self.titel(genre='Fantasy', autor='ende'), ['Die unendliche Geschichte'])
        self.assertEqual(self.titel(sprache='Englisch'), ['The Hobbit'])
        self.assertEqual(self.titel(jahr_von=1970, jahr_bis=1975), ['Momo'])
        self.assertEqual(self.titel(standort='kinder'), ['Momo'])

    def test_status_und_sortierung(self):
        Ausleihe.objects.create(buch=Buch.objects.get(titel='Momo'), ausgeliehen_an='Oma')
        self.assertEqual(self.titel(status='verliehen'), ['Momo'])
        self.assertNotIn('Momo', self.titel(status='verfuegbar'))
        self.assertEqual(self.titel(sortierung='-jahr')[0], 'Die unendliche Geschichte')

    def test_ungueltige_parameter_kein_fehler(self):
        r = self.client.get(reverse('buch_liste'), {'jahr_von': 'abc', 'sortierung': 'passwort'}, **GAST)
        self.assertEqual(r.status_code, 200)

    def test_export(self):
        r = self.client.get(reverse('csv_export'), {'autor': 'ende'}, **GAST)
        text = r.content.decode('utf-8-sig')
        self.assertIn('Momo', text)
        self.assertNotIn('Hobbit', text)


class ImportTests(Basis):
    def importiere(self, text, kodierung='utf-8-sig'):
        datei = SimpleUploadedFile('liste.csv', text.encode(kodierung.replace('-sig', '')))
        r = self.client.post(reverse('csv_import'), {'datei': datei, 'kodierung': kodierung}, **FAMILIE)
        self.assertEqual(r.status_code, 200)
        return r.context['ergebnis']

    def test_liste_ohne_isbn(self):
        e = self.importiere('Titel;Autor;Jahr;Regal\nMomo;Michael Ende;1973;Kinderzimmer\n'
                            'Krabat;Otfried Preußler;1971;Flur\n\n')
        self.assertEqual(e['angelegt'], 2)
        self.assertEqual(Buch.objects.get(titel='Krabat').standort, 'Flur')
        self.assertEqual(Buch.objects.get(titel='Krabat').sprache, 'Deutsch')

    def test_dubletten_ohne_isbn_ueber_titel_und_autor(self):
        e = self.importiere('titel,autor\nder  hobbit,J. R. R. Tolkien\nDer Hobbit,Anderer Autor\n')
        self.assertEqual(e['angelegt'], 1)  # nur der mit anderem Autor
        self.assertEqual(len(e['uebersprungen']), 1)
        # Wiederholen legt nichts neu an
        e = self.importiere('titel,autor\nDer Hobbit,Anderer Autor\n')
        self.assertEqual(e['angelegt'], 0)

    def test_dubletten_ueber_isbn(self):
        Buch.objects.create(titel='Momo', isbn='9783522202101')
        e = self.importiere('title;author;isbn\nMomo (Neuausgabe);Ende;978-3-522-20210-1\n')
        self.assertEqual(e['angelegt'], 0)

    def test_nur_titelspalte_und_windows_kodierung(self):
        e = self.importiere('titel\nGrüße aus Köln\nÄrger im Märchenwald\n', kodierung='cp1252')
        self.assertEqual(e['angelegt'], 2)
        self.assertTrue(Buch.objects.filter(titel='Grüße aus Köln').exists())

    def test_fehlerhafte_zeilen(self):
        e = self.importiere('titel;jahr\n;1999\nGut;abc\nOk;2001\n')
        self.assertEqual(e['angelegt'], 1)
        self.assertEqual(len(e['fehler']), 2)

    def test_ohne_titelspalte(self):
        e = self.importiere('autor;jahr\nEnde;1973\n')
        self.assertEqual(e['angelegt'], 0)
        self.assertTrue(e['fehler'])
