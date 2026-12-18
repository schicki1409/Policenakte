# Sicherheitshinweise

Der Capitol Versicherungsmanager verwaltet persönliche Vertragsdaten und Dokumente. Bitte behandle Sicherheitsmeldungen vertraulich.

## Sicherheitslücke melden

Melde Sicherheitslücken über ein [privates Security Advisory auf GitHub](https://github.com/schicki1409/capitol-versicherungsmanager/security/advisories/new). Öffne für Details keine öffentliche Issue und veröffentliche keine Zugangs- oder Vertragsdaten.

Hilfreich sind eine Beschreibung des Angriffs, die betroffenen Dateien oder Endpunkte sowie ein reproduzierbarer Nachweis, sofern möglich. Bitte teste nur eigene oder ausdrücklich für Tests freigegebene Installationen.

## Betrieb

Die mitgelieferte Compose-Konfiguration ist für einen lokalen Betrieb vorgesehen und bindet den HTTP-Port an `127.0.0.1`. Verwende für einen anderen Betrieb eine separate, ausdrücklich abgesicherte Konfiguration mit HTTPS, aktueller PostgreSQL-Version und begrenzten Netzwerkzugriffen.
