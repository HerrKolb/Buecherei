from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Profil(models.Model):
    """Rolle eines Benutzers in der Bücher-App (wird aus Authentik abgeglichen)."""

    ADMIN = 'admin'
    MITGLIED = 'mitglied'
    LESER = 'leser'
    ROLLEN = [
        (ADMIN, 'Admin'),
        (MITGLIED, 'Familienmitglied'),
        (LESER, 'Leser'),
    ]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='profil')
    rolle = models.CharField('Rolle', max_length=10, choices=ROLLEN, default=LESER)

    class Meta:
        verbose_name = 'Profil'
        verbose_name_plural = 'Profile'

    def __str__(self):
        return f'{self.user.username} ({self.get_rolle_display()})'


class Buch(models.Model):
    ZUSTAND = [
        ('neu', 'Neu'),
        ('gut', 'Gut'),
        ('gebraucht', 'Gebraucht'),
        ('beschaedigt', 'Beschädigt'),
    ]

    titel = models.CharField('Titel', max_length=300)
    untertitel = models.CharField('Untertitel', max_length=300, blank=True)
    autor = models.CharField('Autor(en)', max_length=300, blank=True,
                             help_text='Mehrere Autoren mit Semikolon trennen.')
    isbn = models.CharField('ISBN', max_length=20, blank=True, db_index=True)
    verlag = models.CharField('Verlag', max_length=200, blank=True)
    jahr = models.PositiveSmallIntegerField('Erscheinungsjahr', null=True, blank=True)
    sprache = models.CharField('Sprache', max_length=50, blank=True, default='Deutsch')
    genre = models.CharField('Genre', max_length=100, blank=True)
    schlagwoerter = models.CharField('Schlagwörter', max_length=300, blank=True,
                                     help_text='Durch Komma getrennt.')
    standort = models.CharField('Standort / Regal', max_length=100, blank=True)
    zustand = models.CharField('Zustand', max_length=12, choices=ZUSTAND, blank=True)
    notizen = models.TextField('Notizen', blank=True)
    cover = models.ImageField('Cover', upload_to='cover/', null=True, blank=True)

    angelegt_von = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                     null=True, blank=True, related_name='+')
    angelegt_am = models.DateTimeField(auto_now_add=True)
    geaendert_am = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Buch'
        verbose_name_plural = 'Bücher'
        ordering = ['titel']

    def __str__(self):
        return f'{self.titel} ({self.autor})' if self.autor else self.titel

    @property
    def offene_ausleihe(self):
        # nutzt prefetch_related('ausleihen'), falls vorhanden
        for a in self.ausleihen.all():
            if a.zurueck_am is None:
                return a
        return None

    @property
    def verfuegbar(self):
        return self.offene_ausleihe is None

    @property
    def schlagwort_liste(self):
        return [s.strip() for s in self.schlagwoerter.split(',') if s.strip()]


class Ausleihe(models.Model):
    buch = models.ForeignKey(Buch, on_delete=models.CASCADE, related_name='ausleihen',
                             verbose_name='Buch')
    ausgeliehen_an = models.CharField('Ausgeliehen an', max_length=200)
    ausgeliehen_am = models.DateField('Ausgeliehen am', default=timezone.localdate)
    faellig_am = models.DateField('Rückgabe bis', null=True, blank=True)
    zurueck_am = models.DateField('Zurück am', null=True, blank=True)
    notiz = models.CharField('Notiz', max_length=300, blank=True)
    erfasst_von = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name='+')

    class Meta:
        verbose_name = 'Ausleihe'
        verbose_name_plural = 'Ausleihen'
        ordering = ['-ausgeliehen_am', '-id']
        constraints = [
            # Ein Buch kann nur einmal gleichzeitig verliehen sein
            models.UniqueConstraint(fields=['buch'], condition=Q(zurueck_am__isnull=True),
                                    name='eine_offene_ausleihe_pro_buch'),
        ]

    def __str__(self):
        return f'{self.buch.titel} → {self.ausgeliehen_an}'

    @property
    def ueberfaellig(self):
        return (self.zurueck_am is None and self.faellig_am is not None
                and self.faellig_am < timezone.localdate())
