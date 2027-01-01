# Policenakte

Ein lokal selbst gehosteter Prototyp für die persönliche Verwaltung von Versicherungsverträgen, Beiträgen, Unterlagen und Kündigungsfristen.

**Stable · Version 0.3**
Die App-Version wird in `app.py` gepflegt und im Footer sowie in den FastAPI-Metadaten ausgegeben.

## Screenshots

- [Anmelden](docs/screenshots/login.png)
- [Dashboard](docs/screenshots/dashboard.png)
- [Policendetail](docs/screenshots/policy-detail.png)
- [Alle Policen](docs/screenshots/policies.png)
- [Familienübersicht](docs/screenshots/family.png)
- [Kostenübersicht](docs/screenshots/costs.png)

## Konzept und Umfang

**MVP**

- Policen mit Anbieter, optionaler Versicherer-Domain, Versicherungsart, Versicherungsnummer, Beitrag und Vertragsdaten erfassen; das Anbieter-Icon wird als Favicon von dieser Domain geladen
- Duplikatwarnung in Policenliste und Detailansicht bei gleicher normalisierter Versicherungsnummer, gleicher Versicherungsart oder, falls Nummern fehlen, gleichem Versicherer, Name und Vertragsbeginn
- Kündigungsdatum aus Vertragsende minus Kündigungsfrist berechnen
- Beim nächsten Login werden eigene Policen mit erreichtem oder überschrittenem Vertragsende aktiv zur Bestätigung oder einjährigen Verlängerung abgefragt
- Fristen der kommenden 90 Tage auf dem Dashboard zeigen
- monatliche Kalenderansicht mit den nächsten fünf Beitragsfälligkeiten
- Wiederkehrende Beiträge auf Jahreswerte hochrechnen; einmalige Beiträge sind ausgeschlossen
- mehrere PDF-, PNG- und JPEG-Unterlagen mit Dokumentart und Datum pro Police chronologisch ablegen und intern vorschauen
- Dokumente in der Vertragsakte anhand des selbst gewählten Dokumentdatums nach Jahr und Monat gliedern
- Uploads lokal per OCR auslesen (PDF bis 20 Seiten; größere PDFs ohne OCR zur manuellen Prüfung), Zusammenfassung und Dokumentart vorschlagen und erst nach Bestätigung ablegen
- Dokumentart, Datum und Zusammenfassung bereits abgelegter Dokumente nachträglich bearbeiten
- Bei der Dokumentart „Neue Beitragsrechnung“ können der aktuelle Beitrag und Rhythmus frei angepasst werden; der Vertragsbeginn bleibt unverändert
- Beim Anlegen einer Police Vertragsdaten per lokalem OCR auslesen, Formularfelder vorschlagen, bekannte Versicherer-Domains ergänzen und den geprüften Upload direkt der neuen Vertragsakte zuordnen
- Familienübersicht für eigene und ausdrücklich freigegebene Policen mit Kostenanteilen pro beteiligtem Benutzerkonto
- Kostenübersicht nach Versicherungsart und Versicherer; sie berücksichtigt den eigenen Anteil an geteilten Policen
- Änderungsverlauf pro Police und als Aktivitätsübersicht: Änderungen an Vertragsdaten, Freigaben und Dokumenten mit Benutzer und Zeitpunkt

**Benutzerverwaltung**

- Registrierung mit E-Mail-Adresse und Passwort
- Login wahlweise per E-Mail oder Benutzername für lokale Konten ohne E-Mail-Adresse
- Administrationsbereich zur Kontoübersicht, lokalen Kontoanlage, Rollenverwaltung, Aktivierung und temporären Passwortzurücksetzung
- Administrator-Aktionen werden protokolliert; Konten werden deaktiviert statt gelöscht, damit zugehörige Policen erhalten bleiben
- Pflichtangabe eines Klarnamens bei der Registrierung; Name später im Profil änderbar
- Persönliche Darstellungseinstellung: Hell, Dunkel oder Systemeinstellung
- DE/EN-Sprachumschalter mit lokaler, vordefinierter Übersetzung der Oberfläche und Browser-Meldungen; die Auswahl wird pro Benutzerkonto gespeichert
- E-Mail-Verifizierung nach Registrierung
- Login/Logout mit Session-Management
- Passwort-Zurücksetzen per E-Mail
- Passwortänderung im Profil; vorläufige Startpasswörter können beim ersten Login geändert werden
- Rollenbasierte Zugriffskontrolle (Admin und User)
- Administratorkonten sind auf Benutzerverwaltung und Profileinstellungen beschränkt; sie können keine Policenfunktionen verwenden
- Alle Policen und Dokumente sind durch Anmeldung geschützt
- Einzelne Policen mit einem bestehenden, verifizierten Benutzerkonto per E-Mail sofort teilen und gemeinsam bearbeiten
- Kostenanteile pro geteilter Police prozentual festlegen; der Eigentümer trägt den verbleibenden Anteil
- Gemeinsame Policen nach den verknüpften Benutzerkonten und deren Kostenanteilen überblicken

Die Versicherungsart kann aus einer Dropdown-Liste gewählt oder als eigene Kategorie angelegt werden.

**Bewusste Grenzen des Prototyps**

- Keine Anmeldung oder Vertragsverbindung zu Versicherungsportalen, kein automatischer Vertragsimport. Wenn eine Versicherer-Domain hinterlegt ist, lädt der Browser deren Favicon direkt vom Versicherer-Host.
- Der Vertragsbeginn dient als erster Zahlungstermin im Kalender; weicht die tatsächliche Beitragsfälligkeit davon ab, zeigt der Kalender entsprechend nur eine Näherung
- Es gibt keine eigenständige Familienmitglied-Verwaltung; Policen werden gezielt mit einzelnen Benutzerkonten geteilt. Familien- und Kostenübersichten zeigen ausschließlich eigene oder ausdrücklich freigegebene Policen. Nur der Eigentümer kann Freigaben verwalten oder die Police löschen.
- Im Änderungsverlauf werden keine Dokumentdateien oder OCR-Zusammenfassungen gespeichert; protokolliert werden nur Dokumentname, Aktion und ausgewählte Vertragsdatenänderungen.
- Konten ohne E-Mail-Adresse können keinen E-Mail-Passwort-Reset verwenden; ihr Passwort lässt sich im angemeldeten Profil ändern.
- Keine Rechtsberatung; Vertragsbedingungen und Fristen bitte anhand der Police prüfen
- PostgreSQL-Tabellen werden beim Start angelegt; produktive Schemaänderungen benötigen später Migrationen

## Voraussetzungen und Start

Docker muss auf dem Rechner installiert sein. Unter Ubuntu 24.04 kannst du Docker samt Compose-Plugin so installieren und starten:

```bash
sudo apt update
sudo apt install docker.io docker-compose-v2
sudo systemctl enable --now docker
docker --version
docker compose version
```

Falls `docker compose version` trotz Installation nicht funktioniert, fehlt das Compose-Plugin. Falls Docker mit „permission denied" antwortet, nutze für die folgenden Docker-Befehle zunächst `sudo docker compose ...`. Der Zugriff auf die Docker-Gruppe entspricht weitreichenden Administratorrechten.

1. `.env.example` nach `.env` kopieren.
2. Alle Werte in `.env` konfigurieren:
   - `POSTGRES_PASSWORD` und `APP_SECRET_KEY` durch lange Zufallswerte ersetzen
   - SMTP-Einstellungen für E-Mail-Versand konfigurieren (z.B. Gmail mit App-Passwort)
   - `APP_BASE_URL` auf deine Installations-URL setzen
3. Im Projektordner `docker compose up --build -d` ausführen (bei fehlenden Rechten: `sudo docker compose up --build -d`).
4. Im Browser `http://localhost:8000` öffnen.
5. Ein Konto registrieren und die E-Mail-Adresse bestätigen.

Die Anwendung bindet absichtlich nur an `127.0.0.1` und ist somit nicht aus dem Heimnetz erreichbar. Nicht auf einem öffentlich erreichbaren Server oder mit geöffneter Portweiterleitung betreiben.

## SMTP-Konfiguration

Für den E-Mail-Versand (Registrierung, Passwort-Zurücksetzen) werden SMTP-Zugangsdaten benötigt.

**Beispiel: Gmail**

1. In deinem Google-Konto 2-Faktor-Authentifizierung aktivieren
2. Ein App-Passwort erstellen: [Google App Passwords](https://myaccount.google.com/apppasswords)
3. In `.env` eintragen:
   ```
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USER=deine-email@gmail.com
   SMTP_PASSWORD=dein-app-passwort
   SMTP_FROM=deine-email@gmail.com
   SMTP_USE_TLS=true
   ```

**Beispiel: Andere Provider**

- **Mailgun**: `SMTP_HOST=smtp.mailgun.org`, `SMTP_PORT=587`
- **SendGrid**: `SMTP_HOST=smtp.sendgrid.net`, `SMTP_PORT=587`
- **Outlook**: `SMTP_HOST=smtp.office365.com`, `SMTP_PORT=587`

## Daten und Datenschutz

PostgreSQL-Daten und Dokumente liegen in separaten Docker-Volumes (`postgres_data`, `insurance_documents`) und bleiben bei einem Container-Neustart erhalten. Dokument-Metadaten (Police, Dokumentart und Datum) werden in PostgreSQL gespeichert; die Datei selbst liegt im Dokument-Volume statt als Binärdatenbankfeld. Dokumente werden nicht verschlüsselt. Das schützt nicht vor einem kompromittierten Rechner oder einem Zugriff mit Docker-Rechten. Sichere den Host und seine Backups entsprechend; `.env` enthält Zugangsdaten und gehört nicht in Git.

Policen sind jeweils einem Eigentümerkonto zugeordnet. Der Eigentümer kann eine Police sofort für ein anderes verifiziertes Konto freigeben; beide Konten können Police und Unterlagen bearbeiten. Der Eigentümer verwaltet die Freigaben und ist für Löschen zuständig. Prozentanteile geteilter Policen dürfen zusammen höchstens 100 % ergeben; der nicht anderweitig zugewiesene Anteil verbleibt beim Eigentümer. Dashboard, Policenliste, Beitragskalender und Kostenübersicht zeigen den persönlichen Kostenanteil. Familienübersicht und Änderungsverlauf beschränken sich auf eigene oder aktuell freigegebene Policen; eigene protokollierte Aktionen bleiben zusätzlich in der persönlichen Aktivitätsübersicht sichtbar. Bei der Umstellung bestehender Daten werden bisher nicht zugeordnete Policen dem zuerst registrierten Konto zugewiesen.

Passwörter werden mit bcrypt gehasht und niemals im Klartext gespeichert. E-Mail-Adressen werden validiert und für die Verifizierung verwendet.

Die Dokumentablage akzeptiert maximal 15 MB pro PDF/JPEG/PNG und prüft Dateiendung sowie Dateisignatur. Die OCR unterstützt PDF-Dateien mit bis zu 20 Seiten; größere PDFs werden ohne OCR als manuelle Prüfung abgelegt. Dokumente werden mit zufälligen Dateinamen gespeichert und innerhalb der App inline angezeigt, nicht als Download angeboten.

Die OCR-Auswertung läuft lokal im App-Container mit Tesseract; Dokumente oder erkannte Texte werden nicht an externe Dienste übertragen. Die Zusammenfassung ist ein begrenzter Auszug erkannter Textstellen, die vorgeschlagene Dokumentart basiert auf lokalen Schlüsselwortregeln. Beides kann fehlerhaft sein und muss vor dem Ablegen geprüft werden. Rohes OCR-Transkript wird nicht gespeichert; nur die bestätigte Zusammenfassung bleibt beim Dokument.

Stoppen: `docker compose down`. Das löscht Container, aber nicht die Daten-Volumes. Für einen vollständigen Datenverlust wäre zusätzlich das explizite Entfernen der Volumes erforderlich.

## Mögliche nächste Ausbaustufen

1. Automatisierte Erinnerungen (z. B. E-Mail oder Kalenderexport) mit konfigurierbarem Vorlauf
2. Import und getesteter Restore-Ablauf für Police-Exporte
3. Anbieter-Kontaktdaten
4. PostgreSQL-Migrationen und erweiterte Tests der Web-Routen

## Tutorial und neue Funktionen

Das Tutorial wird pro Benutzer über `users.tutorial_version` gespeichert und nach der ersten Anmeldung angezeigt. Bei neuen Funktionen `TUTORIAL_VERSION` in `app.py` erhöhen und die neuen Schritte in `TUTORIAL_STEPS` mit der passenden Version ergänzen. Benutzer sehen dann nur die Schritte, die seit ihrer letzten Tutorial-Version neu sind.

## Sprache / Language

Die Oberfläche kann über den DE/EN-Umschalter in der Kopfzeile zwischen Deutsch und Englisch gewechselt werden. Die Übersetzungen sind lokal und vordefiniert; es wird kein externer Übersetzungsdienst verwendet. Die Einstellung wird in der Session und im Benutzerkonto gespeichert. Interne Formularwerte, URLs, Dokumenttypen und Kategorien bleiben dabei unverändert.

The interface can be switched between German and English using the DE/EN selector in the header. Translations are predefined locally and do not use an external translation service. The preference is stored in the session and user account; internal form values, URLs, document types and category identifiers remain unchanged.

## Entwicklung und Tests

Die Tests verwenden eine In-Memory-SQLite-Datenbank und benötigen keine laufende PostgreSQL-Instanz. Für die OCR-Tests werden die Python-Abhängigkeiten sowie Tesseract mit den Sprachpaketen `deu` und `eng` benötigt.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
APP_SECRET_KEY=test-only-secret python -m unittest discover -s tests -v
```

Unter Ubuntu installierst du die fehlenden Systempakete mit:

```bash
sudo apt install tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng
```

Der GitHub-Workflow in `.github/workflows/tests.yml` führt denselben Testlauf aus.

## Mitwirken und Sicherheit

Hinweise für Beiträge stehen in [CONTRIBUTING.md](CONTRIBUTING.md). Sicherheitslücken bitte vertraulich über [SECURITY.md](SECURITY.md) melden und keine sensiblen Daten in Issues oder Pull Requests veröffentlichen.

## Lizenz

Dieses Projekt wird unter der [GNU General Public License Version 3](LICENSE) veröffentlicht.

## Police-Export

Auf der Detailseite einer Police steht ein **ZIP-Export** zur Verfügung. Das Archiv enthält:

- `policy.json` mit den Polizei-, Freigabe- und Änderungsdaten,
- `documents/JJJJ-MM-TT_Dokumenttyp_Originalname` für jede Dokumentdatei,
- `legacy/` für einen älteren Anhang ohne erfasstes Dokumentdatum.

Bestätigte und noch zu prüfende Dokumente werden einbezogen. Dateinamen werden für die Übergabe bereinigt; bei gleicher Kombination aus Datum, Dokumenttyp und Dateiname wird die Dokument-ID ergänzt. Zugangsdaten und Token werden nicht exportiert.

## NAS-Betrieb mit verschlüsseltem Speicher

Die optionale Datei `compose.nas.yaml` ersetzt die Docker-Named-Volumes durch Bind-Mounts auf einen **vom NAS verschlüsselten Ordner**. Sie ist für einen ressourcenschonenden Betrieb gedacht: Datenbank mit 1 CPU/1 GB und App mit 1 CPU/2 GB.

Voraussetzung ist ein verschlüsselter NAS-Shared-Folder oder ein entsprechend verschlüsseltes NAS-Volume. Setze `NAS_DATA_ROOT` auf dessen Pfad und starte die zusätzliche Konfiguration:

```bash
export NAS_DATA_ROOT=/pfad/zu/verschlüsseltem/ordner
mkdir -p "$NAS_DATA_ROOT/postgres" "$NAS_DATA_ROOT/uploads"
docker compose -f compose.yaml -f compose.nas.yaml up --build -d
```

Die Ordner müssen für die Container-Benutzer beschreibbar sein; bitte keine pauschalen `777`-Rechte verwenden. `APP_BIND_ADDRESS` bleibt standardmäßig auf `127.0.0.1`. Für einen Zugriff aus dem Heimnetz muss der Port bewusst auf die NAS-Adresse begrenzt und der Verkehr per HTTPS/Reverse-Proxy abgesichert werden.

**Wichtige Grenze:** Docker und PostgreSQL verschlüsseln ihre Datendateien nicht automatisch. Der verschlüsselte NAS-Speicher schützt die Dateien im Ruhezustand, etwa beim Diebstahl der Festplatten. Root oder ein Docker-Administrator kann auf einem laufenden System jedoch auf die bereits entschlüsselten Mounts zugreifen; ein Schutz davor erfordert zusätzliche NAS-Berechtigungen, Isolation oder eine andere Speicherarchitektur.

## Read-only-Freigaben und Abbuchungserinnerungen

Bei einer Freigabe kann der Eigentümer **Nur lesen** auswählen. Lesende können Police, Verlauf, Dokumente und ZIP-Export ansehen, aber keine policenbezogenen Änderungen, Uploads, Bestätigungen oder Löschungen vornehmen. Der Server lehnt diese Aktionen mit `403` ab. Bestehende Freigaben bleiben zunächst Bearbeitungsrechte und können im Freigabedialog umgestellt werden.

Der Eigentümer kann auf der Policenseite eine **E-Mail-Erinnerung 7 Tage vor der nächsten erwarteten Abbuchung** aktivieren; standardmäßig ist sie aus. Versand geht nur an die verifizierte E-Mail-Adresse des Eigentümers, nicht automatisch an mitverwaltende Benutzer. Pro Police und Abbuchung wird eine persistente Deduplikation geführt; parallele Läufe werden datenbankseitig serialisiert. Bei SMTP-Fehlern wird der nächste Lauf erneut versuchen. Ein Absturz nach erfolgreicher SMTP-Annahme aber vor dem Datenbank-Commit kann zu einer erneuten Mail führen (At-least-once-Zustellung). Ein erneutes Aktivieren sendet eine bereits verarbeitete Abbuchung nicht erneut.

Den Versand job startest du mit:

```bash
./scripts/send_reminders.sh
# Für die NAS-Compose-Konfiguration:
COMPOSE_OVERLAY=1 ./scripts/send_reminders.sh
```

Ein möglicher Cron-Eintrag für täglich um 08:00 Uhr:

```cron
0 8 * * * cd /pfad/zum/projekt && ./scripts/send_reminders.sh
```

Für das NAS muss `COMPOSE_OVERLAY=1` vor dem Skriptaufruf stehen; die Compose-Variablen werden aus der Projekt-`.env` gelesen.

## NAS-Backup per Cron und GPG

`scripts/nas_backup.sh` erstellt einen PostgreSQL-Dump und ein Archiv der Dokumentdateien, packt beide in ein TAR-Archiv und verschlüsselt es mit GPG/AES256. Das Ergebnis liegt als `.tar.gpg` mit optionaler SHA256-Prüfsumme im Zielordner. Ältere Backups werden nach `BACKUP_RETENTION_DAYS` (Standard: 30 Tage) entfernt.

Voraussetzungen sind Docker, GPG, TAR, `flock`, `findmnt` und ein bereits gemounteter, verschlüsselter Backup-Ordner. Das Skript sperrt parallele Läufe, stoppt die App für Dump und `docker cp` und startet sie anschließend wieder. Das Archiv wird erst nach erfolgreichem GPG-Lauf atomar abgelegt. Der Zielordner darf nicht unbeabsichtigt auf dem Root-Dateisystem liegen; dafür ist `BACKUP_ALLOW_ROOT_FS=1` nur als explizite Ausnahme vorgesehen. `BACKUP_EXPECTED_MOUNT` muss der konkrete NAS-Mountpunkt sein. Das Skript kann die Verschlüsselung des NAS nicht selbst prüfen; diese muss beim Einrichten des verschlüsselten Shares beziehungsweise Volumes ausdrücklich konfiguriert und kontrolliert werden.

Verwende eine separate Env-Datei, beispielsweise `/etc/policenakte-backup.env`. Sie muss root oder dem Cron-Benutzer gehören und darf nur vom Besitzer gelesen oder geschrieben werden (empfohlen: Modus `600`):

```bash
NAS_BACKUP_DIR=/pfad/zu/verschlüsseltem/backup/ordner
BACKUP_EXPECTED_MOUNT=/pfad/zum/nas/mount
BACKUP_PASSPHRASE=replace-with-a-long-random-passphrase
POSTGRES_PASSWORD=replace-with-the-database-password
COMPOSE_OVERLAY=1
BACKUP_RETENTION_DAYS=30
```

Die Passphrase muss mindestens 16 Zeichen lang sein und gehört nicht in die Crontab. Starte das Backup manuell mit:

```bash
BACKUP_ENV_FILE=/etc/policenakte-backup.env ./scripts/nas_backup.sh
```

Ein möglicher täglicher Cron-Eintrag um 02:00 Uhr:

```cron
0 2 * * * cd /pfad/zum/projekt && BACKUP_ENV_FILE=/etc/policenakte-backup.env ./scripts/nas_backup.sh
```

Das Archiv enthält `database.dump` und `documents.tar`. Ein Restore sollte vor produktiver Nutzung in einer Testumgebung geübt werden; das Skript erstellt nur Backups und führt keinen Restore aus.
