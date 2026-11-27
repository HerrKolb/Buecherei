# Bücher

Django-App für unsere Bücher: erfassen, suchen, verleihen. Läuft auf
**buecher.beikolbs.de** als Docker-Container hinter Caddy; die Anmeldung
übernimmt **Authentik**. Aufbau wie *familytree*.

## Funktionen

* **Suche** über Titel, Untertitel, Autor, ISBN, Verlag, Genre, Schlagwörter,
  Standort und Notizen (jedes Suchwort muss irgendwo vorkommen), dazu Filter
  nach Autor, Genre, Sprache, Standort, Erscheinungsjahr (von/bis) und Status
  (verfügbar/verliehen), sortierbar
* **Bücher** anlegen, bearbeiten, löschen, optional mit Cover-Bild
* **Ausleihen**: an wen, seit wann, zurück bis wann; Rückgabe mit einem Klick,
  Übersicht aller verliehenen Bücher (überfällige rot), Verlauf je Buch.
  Ein Buch kann nur einmal gleichzeitig verliehen sein (Datenbank-Constraint).
* **CSV-Import** einer vorhandenen Bücherliste – ISBN ist nicht nötig, Dubletten
  werden über ISBN bzw. Titel + Autor erkannt, Import ist wiederholbar
* **CSV-Export** der (gefilterten) Liste, Excel-tauglich

## Betrieb auf dem Server

```
cd /opt/beikolbs/buecher
cp .env.example .env        # Werte eintragen (openssl rand -hex 32)
mkdir -p media              # Cover-Bilder, gehört rainer (UID 1000)
docker compose up -d --build
docker compose logs -f web
```

* `web`: Django 5.2 mit gunicorn, nur im Docker-Netz `proxy` erreichbar (kein offener Port)
* `db`: PostgreSQL 16, Daten im Volume `db_data`
* Cover-Bilder: Ordner `./media`

Update: `git pull && docker compose up -d --build` (Migrationen laufen beim Start automatisch).

### Anmeldung und Rollen

Caddy prüft jede Anfrage über Authentik (Forward-Auth) und reicht Benutzer,
Name, E-Mail und Gruppen als `X-Authentik-*`-Header weiter (`katalog/auth.py`).

| Authentik-Gruppe | Rolle | Darf |
|---|---|---|
| `admin` | Admin | alles, inkl. Löschen und Django-Admin unter `/admin/` |
| `familie` | Familienmitglied | suchen, anlegen, bearbeiten, verleihen, importieren |
| `gast` | Leser | nur suchen und ansehen (inkl. CSV-Export) |
| andere | – | kein Zugriff (403) |

* Ist jemand in mehreren Gruppen, gewinnt die höchste Rolle.
* Benutzer werden beim ersten Besuch angelegt; Name, E-Mail und Rolle werden
  bei **jeder** Anfrage mit Authentik abgeglichen – eine Gruppenänderung in
  Authentik wirkt also sofort.
* Leser: Die Middleware lehnt jede Anfrage außer GET/HEAD/OPTIONS ab;
  zusätzlich prüfen die Views (`@schreibrecht_erforderlich`, `@admin_erforderlich`),
  und die Templates zeigen Ändern-Knöpfe nur bei `darf_bearbeiten`.
* Gruppen in `.env`: `AUTHENTIK_ADMIN_GROUPS`, `AUTHENTIK_ALLOWED_GROUPS`,
  `AUTHENTIK_READONLY_GROUPS` (jeweils kommagetrennt).

Authentik: Proxy-Provider „Forward Auth (einzelne Anwendung)“ für
`https://buecher.beikolbs.de`, Anwendung an `admin`, `familie` und `gast`
binden (sonst kommen Gäste gar nicht erst bis zur App), Embedded Outpost zuordnen.

Caddy:

```
buecher.beikolbs.de {
	route {
		reverse_proxy /outpost.goauthentik.io/* authentik:9000
		request_header -X-Authentik-Username
		request_header -X-Authentik-Groups
		request_header -X-Authentik-Email
		request_header -X-Authentik-Name
		forward_auth authentik:9000 {
			uri /outpost.goauthentik.io/auth/caddy
			copy_headers X-Authentik-Username X-Authentik-Groups X-Authentik-Email X-Authentik-Name
			trusted_proxies private_ranges
		}
		reverse_proxy buecher:8000
	}
}
```

### Bücherliste importieren

Menü **Import** (Admin/Familie). CSV mit Kopfzeile, Trennzeichen `;` oder `,`,
UTF-8 oder Windows/Excel-Kodierung. Pflicht ist nur die Spalte `titel`:

```
titel;autor;jahr;genre;standort
Der Hobbit;J. R. R. Tolkien;1937;Fantasy;Wohnzimmer
```

Weitere Spalten: `untertitel`, `isbn`, `verlag`, `sprache` (Standard „Deutsch“),
`schlagwoerter`, `zustand` (neu/gut/gebraucht/beschädigt), `notizen`.
Englische und gängige deutsche Varianten (`title`, `author`, `Regal`,
`Bemerkung` …) werden ebenfalls erkannt.

### Datensicherung

```
# Datenbank
docker compose exec -T db pg_dump -U buecher -Fc buecher > buecher_$(date +%F).dump
# Cover-Bilder
tar czf buecher_media_$(date +%F).tar.gz media
```

Wiederherstellen:

```
docker compose exec -T db pg_restore -U buecher -d buecher --clean --if-exists < buecher_2026-11-26.dump
```

Zusätzlich exportiert **CSV-Export** in der Suche jederzeit die Bücherliste.

## Lokale Entwicklung

```
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

`.env` für die Entwicklung (SQLite, klassisches Django-Login):

```
DJANGO_DEBUG=True
AUTH_MODE=local
DB_ENGINE=sqlite
```

```
python manage.py migrate
python manage.py createsuperuser                  # ist automatisch Admin
python manage.py setze_rolle <name> mitglied      # oder: admin, leser
python manage.py runserver
```

Tests (alle drei Rollen, Suche, Import):

```
DJANGO_DEBUG=True DB_ENGINE=sqlite python manage.py test
```

## Hinweis zu Django 5

Ab Django 5.0 wertet `RemoteUserMiddleware.__call__()` den Rückgabewert von
`process_request()` nicht mehr aus. Eine 403-Antwort, die dort zurückgegeben
wird, verpufft also stillschweigend. `katalog/auth.py` prüft deshalb in einem
eigenen `__call__()`. Das gilt auch für familytree, falls es auf Django 5
aktualisiert wird.
