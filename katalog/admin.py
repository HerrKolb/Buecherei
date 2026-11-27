from django.contrib import admin

from .models import Ausleihe, Buch, Profil


class AusleiheInline(admin.TabularInline):
    model = Ausleihe
    extra = 0
    fields = ['ausgeliehen_an', 'ausgeliehen_am', 'faellig_am', 'zurueck_am', 'notiz']


@admin.register(Buch)
class BuchAdmin(admin.ModelAdmin):
    list_display = ['titel', 'autor', 'jahr', 'genre', 'standort', 'isbn']
    list_filter = ['genre', 'sprache', 'standort', 'zustand']
    search_fields = ['titel', 'untertitel', 'autor', 'isbn', 'verlag', 'schlagwoerter']
    readonly_fields = ['angelegt_von', 'angelegt_am', 'geaendert_am']
    inlines = [AusleiheInline]


@admin.register(Ausleihe)
class AusleiheAdmin(admin.ModelAdmin):
    list_display = ['buch', 'ausgeliehen_an', 'ausgeliehen_am', 'faellig_am', 'zurueck_am']
    list_filter = ['zurueck_am']
    search_fields = ['buch__titel', 'ausgeliehen_an']
    autocomplete_fields = ['buch']


@admin.register(Profil)
class ProfilAdmin(admin.ModelAdmin):
    list_display = ['user', 'rolle']
    list_filter = ['rolle']
