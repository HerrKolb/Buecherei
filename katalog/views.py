import csv
import io

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import AusleiheForm, BuchForm, CsvImportForm, SuchForm
from .models import Ausleihe, Buch
from .rechte import admin_erforderlich, lesen_erforderlich, schreibrecht_erforderlich

SUCHFELDER = ['titel', 'untertitel', 'autor', 'isbn', 'verlag', 'genre',
              'schlagwoerter', 'standort', 'notizen']
CSV_FELDER = ['titel', 'untertitel', 'autor', 'isbn', 'verlag', 'jahr', 'sprache',
              'genre', 'schlagwoerter', 'standort', 'zustand', 'notizen']

# Weitere Spaltennamen, die der Import versteht (klein geschrieben)
CSV_ALIASE = {
    'title': 'titel', 'buch': 'titel', 'buchtitel': 'titel', 'name': 'titel',
    'subtitle': 'untertitel',
    'author': 'autor', 'autoren': 'autor', 'authors': 'autor', 'autor(en)': 'autor',
    'verfasser': 'autor',
    'isbn13': 'isbn', 'isbn10': 'isbn', 'isbn-13': 'isbn', 'isbn-10': 'isbn',
    'publisher': 'verlag',
    'year': 'jahr', 'erscheinungsjahr': 'jahr', 'erschienen': 'jahr',
    'language': 'sprache',
    'kategorie': 'genre', 'category': 'genre', 'rubrik': 'genre',
    'tags': 'schlagwoerter', 'schlagwörter': 'schlagwoerter', 'stichwörter': 'schlagwoerter',
    'regal': 'standort', 'ort': 'standort', 'location': 'standort', 'standort / regal': 'standort',
    'notiz': 'notizen', 'bemerkung': 'notizen', 'bemerkungen': 'notizen', 'notes': 'notizen',
}
ZUSTAND_ALIASE = {'neu': 'neu', 'gut': 'gut', 'gebraucht': 'gebraucht',
                  'beschädigt': 'beschaedigt', 'beschaedigt': 'beschaedigt', 'kaputt': 'beschaedigt'}


def _dubletten_schluessel(titel, autor):
    return (' '.join(titel.lower().split()), ' '.join(autor.lower().split()))


def _vorschlaege():
    """Vorhandene Werte für die Auswahllisten (datalist) in Formularen."""
    def werte(feld):
        return (Buch.objects.exclude(**{feld: ''}).order_by(feld)
                .values_list(feld, flat=True).distinct())
    return {
        'genres': werte('genre'),
        'sprachen': werte('sprache'),
        'standorte': werte('standort'),
    }


def _offen():
    return Ausleihe.objects.filter(buch=OuterRef('pk'), zurueck_am__isnull=True)


def buecher_filtern(params):
    """Wendet Suchformular-Parameter auf die Bücherliste an."""
    form = SuchForm(params or None)
    qs = Buch.objects.annotate(ist_verliehen=Exists(_offen()))
    if not form.is_valid():
        return form, qs.order_by('titel')
    d = form.cleaned_data

    # Freitext: jedes Wort muss in mindestens einem Feld vorkommen
    for wort in d['q'].split():
        bedingung = Q()
        for feld in SUCHFELDER:
            bedingung |= Q(**{f'{feld}__icontains': wort})
        qs = qs.filter(bedingung)

    for feld in ('autor', 'genre', 'sprache', 'standort'):
        if d[feld]:
            qs = qs.filter(**{f'{feld}__icontains': d[feld]})
    if d['jahr_von'] is not None:
        qs = qs.filter(jahr__gte=d['jahr_von'])
    if d['jahr_bis'] is not None:
        qs = qs.filter(jahr__lte=d['jahr_bis'])
    if d['status'] == 'verfuegbar':
        qs = qs.filter(ist_verliehen=False)
    elif d['status'] == 'verliehen':
        qs = qs.filter(ist_verliehen=True)

    sortierung = d['sortierung'] or 'titel'
    return form, qs.order_by(sortierung, 'titel')


# ---------------------------------------------------------------------------
# Lesen (alle Rollen)
# ---------------------------------------------------------------------------
@lesen_erforderlich
def buch_liste(request):
    form, qs = buecher_filtern(request.GET)
    seite = Paginator(qs, 50).get_page(request.GET.get('seite'))
    params = request.GET.copy()
    params.pop('seite', None)
    return render(request, 'katalog/buch_liste.html', {
        'form': form,
        'seite': seite,
        'anzahl': seite.paginator.count,
        'gesamt': Buch.objects.count(),
        'verliehen': Ausleihe.objects.filter(zurueck_am__isnull=True).count(),
        'query_ohne_seite': params.urlencode(),
        'filter_aktiv': any(v for k, v in request.GET.items() if k not in ('q', 'seite', 'sortierung')),
        **_vorschlaege(),
    })


@lesen_erforderlich
def buch_detail(request, pk):
    buch = get_object_or_404(Buch.objects.prefetch_related('ausleihen'), pk=pk)
    return render(request, 'katalog/buch_detail.html', {
        'buch': buch,
        'ausleihe_form': AusleiheForm(),
        'personen': _personen(),
    })


@lesen_erforderlich
def ausleihen_liste(request):
    offen = (Ausleihe.objects.filter(zurueck_am__isnull=True)
             .select_related('buch').order_by('faellig_am', 'ausgeliehen_am'))
    zurueck = (Ausleihe.objects.filter(zurueck_am__isnull=False)
               .select_related('buch').order_by('-zurueck_am')[:30])
    return render(request, 'katalog/ausleihen.html', {'offen': offen, 'zurueck': zurueck})


@lesen_erforderlich
def csv_export(request):
    _, qs = buecher_filtern(request.GET)
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    datum = timezone.localdate().isoformat()
    response['Content-Disposition'] = f'attachment; filename="buecher_{datum}.csv"'
    response.write('﻿')  # BOM, damit Excel Umlaute richtig anzeigt
    writer = csv.writer(response, delimiter=';')
    writer.writerow(CSV_FELDER + ['verliehen'])
    for b in qs:
        writer.writerow([getattr(b, f) if getattr(b, f) is not None else '' for f in CSV_FELDER]
                        + ['ja' if b.ist_verliehen else ''])
    return response


def _personen():
    return (Ausleihe.objects.order_by('ausgeliehen_an')
            .values_list('ausgeliehen_an', flat=True).distinct())


# ---------------------------------------------------------------------------
# Schreiben (admin, familie)
# ---------------------------------------------------------------------------
@schreibrecht_erforderlich
def buch_neu(request):
    form = BuchForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        buch = form.save(commit=False)
        buch.angelegt_von = request.user
        buch.save()
        messages.success(request, f'„{buch.titel}“ wurde angelegt.')
        if 'weiteres' in request.POST:
            return redirect('buch_neu')
        return redirect('buch_detail', pk=buch.pk)
    return render(request, 'katalog/buch_form.html', {'form': form, 'neu': True, **_vorschlaege()})


@schreibrecht_erforderlich
def buch_bearbeiten(request, pk):
    buch = get_object_or_404(Buch, pk=pk)
    form = BuchForm(request.POST or None, request.FILES or None, instance=buch)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Änderungen gespeichert.')
        return redirect('buch_detail', pk=buch.pk)
    return render(request, 'katalog/buch_form.html', {'form': form, 'buch': buch, **_vorschlaege()})


@schreibrecht_erforderlich
@require_POST
def ausleihen(request, pk):
    buch = get_object_or_404(Buch, pk=pk)
    form = AusleiheForm(request.POST)
    if form.is_valid():
        ausleihe = form.save(commit=False)
        ausleihe.buch = buch
        ausleihe.erfasst_von = request.user
        try:
            with transaction.atomic():
                ausleihe.save()
        except IntegrityError:
            messages.error(request, 'Das Buch ist bereits verliehen.')
        else:
            messages.success(request, f'„{buch.titel}“ an {ausleihe.ausgeliehen_an} verliehen.')
    else:
        fehler = '; '.join(e for errs in form.errors.values() for e in errs)
        messages.error(request, f'Ausleihe nicht gespeichert: {fehler}')
    return redirect('buch_detail', pk=buch.pk)


@schreibrecht_erforderlich
@require_POST
def zurueckgeben(request, pk):
    ausleihe = get_object_or_404(Ausleihe, pk=pk, zurueck_am__isnull=True)
    ausleihe.zurueck_am = timezone.localdate()
    ausleihe.save(update_fields=['zurueck_am'])
    messages.success(request, f'„{ausleihe.buch.titel}“ ist zurück.')
    if request.POST.get('weiter') == 'ausleihen':
        return redirect('ausleihen_liste')
    return redirect('buch_detail', pk=ausleihe.buch_id)


@schreibrecht_erforderlich
def csv_import(request):
    form = CsvImportForm(request.POST or None, request.FILES or None)
    ergebnis = None
    if request.method == 'POST' and form.is_valid():
        try:
            text = form.cleaned_data['datei'].read().decode(form.cleaned_data['kodierung'])
        except UnicodeDecodeError:
            messages.error(request, 'Datei lässt sich nicht lesen – andere Zeichenkodierung wählen.')
        else:
            ergebnis = _importieren(text, request.user)
            if ergebnis['angelegt']:
                messages.success(request, f"{ergebnis['angelegt']} Bücher importiert.")
    return render(request, 'katalog/csv_import.html', {
        'form': form, 'ergebnis': ergebnis, 'felder': CSV_FELDER})


class SemikolonDialekt(csv.excel):
    delimiter = ';'


def _importieren(text, user):
    try:
        dialekt = csv.Sniffer().sniff(text[:4096], delimiters=';,\t')
    except csv.Error:
        dialekt = SemikolonDialekt  # z. B. nur eine Spalte
    reader = csv.DictReader(io.StringIO(text), dialect=dialekt)
    reader.fieldnames = [CSV_ALIASE.get(k, k) for k in
                         ((f or '').strip().lower() for f in (reader.fieldnames or []))]
    ergebnis = {'angelegt': 0, 'uebersprungen': [], 'fehler': []}
    if 'titel' not in reader.fieldnames:
        ergebnis['fehler'].append('Spalte „titel“ fehlt in der Kopfzeile.')
        return ergebnis

    vorhandene_isbn = set(Buch.objects.exclude(isbn='').values_list('isbn', flat=True))
    vorhandene_titel = {_dubletten_schluessel(t, a)
                        for t, a in Buch.objects.values_list('titel', 'autor')}
    neue = []
    for nr, zeile in enumerate(reader, start=2):
        daten = {f: (zeile.get(f) or '').strip() for f in CSV_FELDER if f in reader.fieldnames}
        if not any(daten.values()):
            continue  # Leerzeile
        if 'zustand' in daten:
            daten['zustand'] = ZUSTAND_ALIASE.get(daten['zustand'].lower(), '')
        if 'sprache' not in reader.fieldnames:
            daten['sprache'] = 'Deutsch'
        form = BuchForm(data={f: daten.get(f, '') for f in CSV_FELDER})
        if not form.is_valid():
            meldung = '; '.join(f'{k}: {", ".join(v)}' for k, v in form.errors.items())
            ergebnis['fehler'].append(f'Zeile {nr}: {meldung}')
            continue
        buch = form.save(commit=False)
        schluessel = _dubletten_schluessel(buch.titel, buch.autor)
        if buch.isbn and buch.isbn in vorhandene_isbn:
            ergebnis['uebersprungen'].append(f'Zeile {nr}: ISBN {buch.isbn} schon vorhanden')
            continue
        if not buch.isbn and schluessel in vorhandene_titel:
            ergebnis['uebersprungen'].append(
                f'Zeile {nr}: „{buch.titel}“ ({buch.autor or "ohne Autor"}) schon vorhanden')
            continue
        buch.angelegt_von = user
        neue.append(buch)
        vorhandene_titel.add(schluessel)
        if buch.isbn:
            vorhandene_isbn.add(buch.isbn)
    Buch.objects.bulk_create(neue)
    ergebnis['angelegt'] = len(neue)
    return ergebnis


# ---------------------------------------------------------------------------
# Löschen (nur admin)
# ---------------------------------------------------------------------------
@admin_erforderlich
def buch_loeschen(request, pk):
    buch = get_object_or_404(Buch, pk=pk)
    if request.method == 'POST':
        titel = buch.titel
        if buch.cover:
            buch.cover.delete(save=False)
        buch.delete()
        messages.success(request, f'„{titel}“ wurde gelöscht.')
        return redirect('buch_liste')
    return render(request, 'katalog/buch_loeschen.html', {'buch': buch})
