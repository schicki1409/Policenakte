# Mitwirken

Danke, dass du zum Capitol Versicherungsmanager beitragen möchtest. Bitte halte Änderungen klein, nachvollziehbar und auf das jeweilige Anliegen beschränkt.

## Entwicklungsumgebung

- Python 3.12 und die Abhängigkeiten aus `requirements.txt`
- für den Docker-Start Docker mit Compose-Plugin
- für die OCR-Tests Tesseract mit den Sprachpaketen `deu` und `eng`

Kopiere `.env.example` nach `.env` und ersetze alle Platzhalter. Lade weder `.env` noch Zugangsdaten, Dokumente oder andere lokale Daten in das Repository hoch.

## Tests

Die Tests verwenden eine In-Memory-SQLite-Datenbank und benötigen keine laufende PostgreSQL-Instanz. Nach der Installation der Python- und Tesseract-Abhängigkeiten führst du sie mit:

```bash
APP_SECRET_KEY=test-only-secret python -m unittest discover -s tests -v
```

Bitte ergänze für neue Funktionen möglichst einen Test und lasse den vollständigen Testlauf vor einem Pull Request ausführen.

## Pull Requests

Beschreibe in einem Pull Request:

- das Anliegen und den Anlass der Änderung,
- die wichtigsten technischen Entscheidungen,
- die durchgeführten Tests und
- bekannte Grenzen oder offene Punkte.

Öffentliche Issues und Pull Requests dürfen keine Passwörter, Token, persönlichen Vertragsdaten oder anderen sensiblen Informationen enthalten.
