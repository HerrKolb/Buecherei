from django import forms
from django.utils import timezone

from .models import Ausleihe, Buch


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, (forms.Select,)):
                w.attrs.setdefault('class', 'form-select')
            elif isinstance(w, forms.CheckboxInput):
                w.attrs.setdefault('class', 'form-check-input')
            else:
                w.attrs.setdefault('class', 'form-control')


class BuchForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Buch
        fields = ['titel', 'untertitel', 'autor', 'isbn', 'verlag', 'jahr', 'sprache',
                  'genre', 'schlagwoerter', 'standort', 'zustand', 'notizen', 'cover']
        widgets = {
            'notizen': forms.Textarea(attrs={'rows': 3}),
            'genre': forms.TextInput(attrs={'list': 'genre-liste'}),
            'sprache': forms.TextInput(attrs={'list': 'sprache-liste'}),
            'standort': forms.TextInput(attrs={'list': 'standort-liste'}),
        }

    def clean_isbn(self):
        return self.cleaned_data['isbn'].replace('-', '').replace(' ', '').upper()

    def clean_jahr(self):
        jahr = self.cleaned_data['jahr']
        if jahr and jahr > timezone.localdate().year + 1:
            raise forms.ValidationError('Das Jahr liegt in der Zukunft.')
        return jahr


class AusleiheForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Ausleihe
        fields = ['ausgeliehen_an', 'ausgeliehen_am', 'faellig_am', 'notiz']
        widgets = {
            'ausgeliehen_am': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'faellig_am': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'ausgeliehen_an': forms.TextInput(attrs={'list': 'personen-liste',
                                                     'placeholder': 'Name'}),
            'notiz': forms.TextInput(attrs={'placeholder': 'Notiz (optional)'}),
        }

    def clean(self):
        data = super().clean()
        am, bis = data.get('ausgeliehen_am'), data.get('faellig_am')
        if am and bis and bis < am:
            self.add_error('faellig_am', 'Rückgabe kann nicht vor dem Ausleihdatum liegen.')
        return data


SORTIERUNG = [
    ('titel', 'Titel A–Z'),
    ('autor', 'Autor A–Z'),
    ('-jahr', 'Neueste zuerst (Jahr)'),
    ('jahr', 'Älteste zuerst (Jahr)'),
    ('-angelegt_am', 'Zuletzt hinzugefügt'),
]


class SuchForm(BootstrapMixin, forms.Form):
    q = forms.CharField(label='Suche', required=False,
                        widget=forms.TextInput(attrs={
                            'placeholder': 'Titel, Autor, ISBN, Verlag, Schlagwort …',
                            'type': 'search'}))
    autor = forms.CharField(label='Autor', required=False)
    genre = forms.CharField(label='Genre', required=False,
                            widget=forms.TextInput(attrs={'list': 'genre-liste'}))
    sprache = forms.CharField(label='Sprache', required=False,
                              widget=forms.TextInput(attrs={'list': 'sprache-liste'}))
    standort = forms.CharField(label='Standort', required=False,
                               widget=forms.TextInput(attrs={'list': 'standort-liste'}))
    jahr_von = forms.IntegerField(label='Jahr von', required=False, min_value=0)
    jahr_bis = forms.IntegerField(label='Jahr bis', required=False, min_value=0)
    status = forms.ChoiceField(label='Status', required=False, choices=[
        ('', 'Alle'), ('verfuegbar', 'Verfügbar'), ('verliehen', 'Verliehen')])
    sortierung = forms.ChoiceField(label='Sortierung', required=False, choices=SORTIERUNG)


class CsvImportForm(BootstrapMixin, forms.Form):
    datei = forms.FileField(label='CSV-Datei', widget=forms.FileInput(attrs={'accept': '.csv'}))
    kodierung = forms.ChoiceField(label='Zeichenkodierung', initial='utf-8-sig', choices=[
        ('utf-8-sig', 'UTF-8 (Standard)'), ('cp1252', 'Windows / Excel (ANSI)')])
