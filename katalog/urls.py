from django.urls import path

from . import views

urlpatterns = [
    path('',                              views.buch_liste,      name='buch_liste'),
    path('buch/neu/',                     views.buch_neu,        name='buch_neu'),
    path('buch/<int:pk>/',                views.buch_detail,     name='buch_detail'),
    path('buch/<int:pk>/bearbeiten/',     views.buch_bearbeiten, name='buch_bearbeiten'),
    path('buch/<int:pk>/loeschen/',       views.buch_loeschen,   name='buch_loeschen'),
    path('buch/<int:pk>/ausleihen/',      views.ausleihen,       name='ausleihen'),
    path('ausleihe/<int:pk>/zurueck/',    views.zurueckgeben,    name='zurueckgeben'),
    path('ausleihen/',                    views.ausleihen_liste, name='ausleihen_liste'),
    path('import/',                       views.csv_import,      name='csv_import'),
    path('export.csv',                    views.csv_export,      name='csv_export'),
]
