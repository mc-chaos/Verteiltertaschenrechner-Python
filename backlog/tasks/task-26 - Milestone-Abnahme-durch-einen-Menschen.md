---
id: TASK-26
title: '[Milestone] Abnahme durch einen Menschen'
status: Done
assignee: []
created_date: '2026-12-15 17:42'
labels: []
dependencies: []
ordinal: 36000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Abnahme des Projekts durch einen Menschen durchfuehren. Der Task sammelt die Abnahmekriterien des menschlichen Nutzers; die Pruefschritte stehen in docs/abnahme.md. Gate-Voten und Nachweise werden als Kommentare im Task festgehalten, die menschliche Entscheidung als Kommentar im Format 'Menschliche Abnahme: <Name>, <Datum>'.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Vier Playwright-Testdurchlaeufe mit Zufallszahlen, je einer der vier Operanden (+, -, *, /).
- [x] #2 Genau ein Trace pro vollstaendigem Durchlauf: Playwright -> WebUI (Nginx inkl. HTML-Tag fuer die TraceID) -> Browser-JS fuer alle Requests (Ergebnis + Historie) -> Frontend -> Backend (SOAP) inkl. calcops-Microservices -> DB -> MQ (Redis Streams) -> Frontend -> WebUI. Jeder Request der WebUI laeuft unter dieser TraceID; eine neue Berechnung tauscht die TraceID global aus.
- [x] #3 Traces, Metriken und Logs per OTLP erfasst und uebertragen: Fachdaten-Metriken (Nutzung je Grundrechenart, Durchlaufzeiten inkl. Perzentile), Health-Metriken der Health-Endpunkte von DB und MQ, Performance-Metriken von Nginx und die PostgreSQL-Spans ueber pg_otel.
- [x] #4 Dokumentation vollstaendig: Ziel, Plan, Konzept, ADR inkl. weiterer Entscheidungsdokumente, Architektur inkl. Architekturzeichnungen (Infrastruktur + Services), Prozessbeschreibung, Komponentenbeschreibung, Datenflussdiagramm, Security-Architektur und Threat-Model fuer alle Architektur-Bestandteile.
- [x] #5 Keine offenen Hinweise, Pruefpunkte oder Findings.
- [x] #6 Bewertung der Dokumentation durch unabhaengige Rollen (documenter, chronicler) und Freigabe.
- [x] #7 Testlauf durch einen Menschen inkl. Pruefung der TraceID-Vorgabe in oteltui.
- [x] #8 Die Checkliste fuer den Menschen unter docs/abnahme.md ist abgearbeitet, die Entscheidungstabelle ausgefuellt und das Ergebnis (Name, Datum) als Kommentar im Task vermerkt.
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
- 2026-12-18, documenter (unabhaengig): Dokumentationsbewertung Runde 4: FREIGABE. Fruehere Findings behoben; nicht blockierende Praezisierungen (Bats-Testnummer, ADR-003-Relay-Ziel, offene Nachweis-Punkte) nachgezogen bzw. als Auflagen dokumentiert.
- 2026-12-18, chronicler (unabhaengig): Dokumentationspruefung Runde 4: FREIGABE. Validierung reproduziert (588 Unit-, 11 Integrationstests, ruff/pyright/shellcheck/taplo/yamllint sauber, Bats 11/11 neu); nur nicht blockierende Kleinigkeiten.
- Menschliche Abnahme: Sascha, 2026-12-18: abgenommen ohne Einschränkungen.
<!-- COMMENTS:END -->
