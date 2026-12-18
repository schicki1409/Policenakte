# Capitol Versicherungsmanager

Ein lokal selbst gehosteter Prototyp für die persönliche Verwaltung von Versicherungsverträgen, Beiträgen, Unterlagen und Kündigungsfristen.

**Beta · Version 0.7.0**  
Die App-Version wird in `app.py` gepflegt und im Footer sowie in den FastAPI-Metadaten ausgegeben.

## Konzept und Umfang

**MVP**

- Policen mit Anbieter, optionaler Versicherer-Domain, Versicherungsart, Versicherungsnummer, Beitrag und Vertragsdaten erfassen; das Anbieter-Icon wird als Favicon von dieser Domain geladen
- Kündigungsdatum aus Vertragsende minus Kündigungsfrist berechnen
- Fristen der kommenden 90 Tage auf dem Dashboard zeigen
- monatliche Kalenderansicht mit den nächsten fünf Beitragsfälligkeiten
- Wiederkehrende Beiträge auf Jahreswerte hochrechnen; einmalige Beiträge sind ausgeschlossen
- mehrere PDF-, PNG- und JPEG-Unterlagen mit Dokumentart und Datum pro Police chronologisch ablegen und intern vorschauen
- Dokumente in der Vertragsakte anhand des selbst gewählten Dokumentdatums nach Jahr und Monat gliedern
- Uploads lokal per OCR auslesen, Zusammenfassung und Dokumentart vorschlagen und erst nach Bestätigung ablegen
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

Die Auswahlliste der Versicherungsarten orientiert sich an [Versipedia – Alle Versicherungskategorien](https://versipedia.de/versicherungen); vorhandene eigene Kategorien bleiben beim Bearbeiten erhalten.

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

Die Dokumentablage akzeptiert maximal 15 MB pro PDF/JPEG/PNG und prüft Dateiendung sowie Dateisignatur. Die OCR unterstützt PDF-Dateien mit bis zu 20 Seiten. Dokumente werden mit zufälligen Dateinamen gespeichert und innerhalb der App inline angezeigt, nicht als Download angeboten.

Die OCR-Auswertung läuft lokal im App-Container mit Tesseract; Dokumente oder erkannte Texte werden nicht an externe Dienste übertragen. Die Zusammenfassung ist ein begrenzter Auszug erkannter Textstellen, die vorgeschlagene Dokumentart basiert auf lokalen Schlüsselwortregeln. Beides kann fehlerhaft sein und muss vor dem Ablegen geprüft werden. Rohes OCR-Transkript wird nicht gespeichert; nur die bestätigte Zusammenfassung bleibt beim Dokument.

Stoppen: `docker compose down`. Das löscht Container, aber nicht die Daten-Volumes. Für einen vollständigen Datenverlust wäre zusätzlich das explizite Entfernen der Volumes erforderlich.

## Mögliche nächste Ausbaustufen

1. Automatisierte Erinnerungen (z. B. E-Mail oder Kalenderexport) mit konfigurierbarem Vorlauf
2. Datenexport/Import und getesteter Backup-/Restore-Ablauf
3. Anbieter-Kontaktdaten
4. PostgreSQL-Migrationen und erweiterte Tests der Web-Routen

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
