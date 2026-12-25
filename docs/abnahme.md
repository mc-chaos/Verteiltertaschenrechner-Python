# Abnahme: Checkliste für einen Menschen

[README.md](../README.md) → [docs/index.md](index.md) →
**abnahme.md**

Diese Datei bereitet die Abnahme des Gesamtprojekts vor
(Milestone-Task [`TASK-26`](../backlog/tasks/task-26%20-%20Milestone-Abnahme-durch-einen-Menschen.md)).
Sie enthält die Prüfschritte und die Vorlage für die
Entscheidung. Die Abnahme selbst ist ein menschlicher
Schritt: Sie wird hier **nicht** entschieden, kein
Gate-Votum ersetzt sie, und der Status von `TASK-26`
wird dafür nicht gesetzt.

Die Prüfpunkte leiten sich aus den Akzeptanzkriterien von
`TASK-26`, den Erfolgskriterien in
[PROJECT.md](PROJECT.md#erfolgskriterien), der
[Spezifikation](superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md)
und der [Observability-Dokumentation](observability.md) ab. Die technischen
Nachweise stehen in
[nachweise/t26-abnahme-technisch.txt](nachweise/t26-abnahme-technisch.txt).

## Voraussetzungen

- Geprüft wird der aktuelle `main`-Stand nach dem Merge der
  Vorbereitung, nicht dieser Worktree.
- Sauberer Checkout auf `main` mit grünem Basiszustand:
  `scripts/doctor.sh` endet mit Exit-Code `0`.
- Die Python-Umgebung ist synchron (`uv sync`,
  `.venv/bin/python --version` zeigt Python 3.12).
- Die lokale Konfiguration liegt als
  `config/local-secrets.conf` vor (abgeleitet aus
  `config/env-template`, nie versioniert) und enthält
  **alle** Werte ohne Platzhalter. Fehlt die Datei, kann
  `scripts/stack-up.sh --init-local-secrets` sie lokal mit
  zufälligen Werten und `chmod 600` erzeugen; das Skript
  ergänzt auch fehlende Pflicht-Keys einschließlich der
  Seed-Passwörter für `admin`, `user1` und `user2` und
  bricht ab, wenn danach ein Pflicht-Key fehlt.
- Beim Stack-Start erneuert `scripts/stack-up.sh` TLS-
  Zertifikate, die weniger als 48 h Restlaufzeit haben;
  neu erzeugte Zertifikate gelten 30 Tage.
- Rootless Podman mit `podman-compose`, Bash 4+, Git,
  `curl` und die `backlog`-CLI stehen bereit
  (siehe [README.md](../README.md)).
- Für die Dokumentations- und Basisprüfungen stehen
  `shellcheck`, `taplo`, `yamllint`, `ruff`, `pyright`,
  `pytest` und `bats` bereit (über `.venv` bzw. `PATH`).
- Für die E2E-Prüfung genügt die synchronisierte
  Python-Umgebung: `scripts/run-e2e.sh` ruft
  `.venv/bin/pytest` auf, und Playwright startet
  `/usr/bin/chromium-browser`. Node.js/`npm`, eine
  Playwright-Installation und ein Chromium-Download sind
  nicht nötig.

## Stack starten

```bash
scripts/stack-up.sh
# Oberfläche: http://localhost:8080
# Telemetrie live:
podman attach calc-oteltui
```

`scripts/stack-up.sh` bricht fail-fast ab, wenn
`config/local-secrets.conf` fehlt oder noch Platzhalter
enthält. Nur die WebUI veröffentlicht einen Host-Port
(Loopback, Standard `8080`); Frontend, Backend, die vier
`calc-*`-Dienste, PostgreSQL, Redis, Collector und oteltui
bleiben ohne Host-Port.

## Checkliste

Jeder Schritt ist mit Vorgehen und erwartetem Ergebnis
angegeben. Ein Schritt gilt erst als erfüllt, wenn das
erwartete Ergebnis tatsächlich beobachtet wurde — nicht nur,
weil ein Befehl ohne Ausgabe endete.

### 1. Playwright-E2E-Suite mit festen Berechnungen

- [x] `scripts/run-e2e.sh` endet mit Exit-Code `0`. Das
  Skript baut den Stack auf, wartet auf Health- und
  Collector-Bereitschaft, führt die Playwright-Suite aus
  und baut den Stack danach wieder ab (`--keep-up` lässt
  ihn zur Fehlersuche stehen).
- [x] Die Suite in `tests/e2e/test_stack_playwright.py`
  führt zwölf feste Berechnungen aus, die alle vier
  Rechenarten (`+`, `-`, `*`, `/`) abdecken. Geprüft werden
  das angezeigte Ergebnis, die neueste Historienzeile, die
  gemeinsame TraceID von Berechnung und Historienabruf je
  Interaktion sowie ein fehlerfreier Telemetrie-Zustand
  (`accepted_spans > 0`, `failed_spans == 0`, angenommene
  Metrikpunkte und LogRecords > 0).
- [x] Alternativ oder ergänzend werden die vier Rechenarten
  manuell in der WebUI mit selbst gewählten Zufallszahlen
  geprüft; das angezeigte Ergebnis stimmt (Division
  dezimalgenau, auf zehn Nachkommastellen gerundet).

### 2. Genau ein korrelierter Trace pro vollständigem Durchlauf

Für **eine** der Berechnungen aus Schritt 1 wird die
Trace-Kette in `oteltui` geprüft
(`podman attach calc-oteltui`, Trennen mit `Ctrl-p Ctrl-q`).

- [x] Es existiert genau **ein** Trace für den vollständigen
  Durchlauf der Berechnung. Eine neue Berechnung tauscht die
  TraceID global aus (im HTML der Startseite und in allen
  zugehörigen Requests sichtbar).
- [x] Die TraceID ist im HTML der Startseite eingebettet
  (Quelltext der geladenen Seite prüfen: `meta`/Tag mit der
  aktuellen TraceID). Nach einer neuen Berechnung enthält
  die Seite eine andere TraceID.
- [x] Die Kette des Traces deckt den vollständigen Pfad ab:
  Playwright bzw. Browser → WebUI (Nginx, inkl. HTML-Tag für
  die TraceID) → Browser-JS für alle Requests (Ergebnis +
  Historie) → Frontend → Backend (SOAP) inkl.
  `calc-*`-Microservice der gewählten Rechenart → DB →
  MQ (Redis Streams) → Frontend → WebUI.
- [x] Jeder Request der WebUI läuft unter dieser TraceID.
  In der oteltui-Trace-Ansicht sind die beteiligten
  Dienste/Spans entlang dieses Pfads erkennbar (keine
  verwaiste zweite TraceID für denselben Durchlauf).

### 3. Traces, Metriken und Logs per OTLP

- [x] Traces, Metriken und Logs werden per OTLP erfasst und
  über den `otel-collector` übertragen (sichtbar in
  `oteltui` bzw. in der Collector-Ausgabe).
- [x] **Fachdaten-Metriken** sind vorhanden: Nutzung je
  Grundrechenart (Zähler) sowie Durchlaufzeiten als
  SDK-Histogramme. Perzentile werden nicht in der Anwendung
  berechnet, sondern im Observability-Backend (Collector bzw.
  `oteltui`) aus den exportierten Histogrammen ausgewertet.
- [x] **Health-Metriken** der Health-Endpunkte von DB und MQ
  werden ausgewiesen.
- [x] **Performance-Metriken** von Nginx sind vorhanden.
- [x] **PostgreSQL-Spans** sind über `pg_otel` im Trace
  sichtbar und dem aufrufenden Trace zugeordnet.

### 4. Dokumentation vollständig

Die folgenden Dokumente sind vorhanden, aktuell und untereinander
verlinkt erreichbar (Einstieg: [docs/index.md](index.md)):

- [x] Ziel, Plan und Konzept
  ([PROJECT.md](PROJECT.md),
  [Spezifikation](superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md),
  [Plan](superpowers/plans/2026-12-06-verteilter-taschenrechner-plan.md)).
- [x] ADRs inkl. weiterer Entscheidungsdokumente
  ([adr/index.md](adr/index.md), vollständig).
- [x] Architektur inkl. Architekturzeichnungen (Infrastruktur
  + Services) ([architecture.md](architecture.md)).
- [x] Prozessbeschreibung ([workflow.md](workflow.md)).
- [x] Komponentenbeschreibung ([architecture.md](architecture.md)
  und zugehörige Shards).
- [x] Datenflussdiagramm ([architecture.md](architecture.md)).
- [x] Security-Architektur und Threat-Model für alle
  Architektur-Bestandteile ([security.md](security.md)).

### 5. Keine offenen Hinweise, Prüfpunkte oder Findings

- [x] Es gibt keine offenen Hinweise, Prüfpunkte oder
  Findings, die die Abnahme blockieren. Offene Punkte sind
  entweder abgearbeitet oder als bewusste, nicht blockierende
  Auflage in der Entscheidungstabelle benannt.

### 6. Bewertung der Dokumentation durch unabhängige Rollen

- [x] Die Dokumentation wurde durch unabhängige Rollen
  (`documenter`, `chronicler`) bewertet; die Freigabe ist
  erteilt. Nachweise (Gate-Voten) sind als Kommentare in
  `TASK-26` festgehalten.

### 7. Testlauf durch einen Menschen inkl. TraceID in oteltui

- [x] Ein Mensch hat den End-to-End-Testlauf selbst
  durchgeführt (Stack gestartet, Berechnungen ausgelöst,
  Ergebnis und Historie geprüft).
- [x] Die TraceID-Vorgabe wurde in `oteltui` geprüft: Die im
  HTML der Startseite eingebettete TraceID stimmt mit der in
  `oteltui` sichtbaren TraceID des Durchlaufs überein, und
  bei einer neuen Berechnung wechselt sie global.

### 8. Checkliste abgearbeitet und Ergebnis vermerkt

- [x] Alle oben genannten Prüfpunkte sind abgearbeitet.
- [x] Die Entscheidungstabelle unten ist vollständig
  ausgefüllt.
- [x] Das Ergebnis ist als Kommentar in `TASK-26` vermerkt
  (Format: `Menschliche Abnahme: <Name>, <Datum>`).

## Entscheidung festhalten (nur durch einen Menschen)

Diese Vorbereitung trifft keine der folgenden Entscheidungen.
Der Mensch füllt die Tabelle aus; erst danach wird die
Entscheidung in `TASK-26` vermerkt und der Task-Status von
der zuständigen Lane gesetzt.

Vor dem Ausfüllen die
[bekannten Auflagen und Umgebungsbedingungen](#bekannte-auflagen-und-umgebungsbedingungen)
lesen; offene Auflagen sind je betroffener Tabellenzeile zu bewerten und in der
Spalte „Anmerkung" festzuhalten.

| Nr | Prüfpunkt | Erfüllt (ja/nein) | Anmerkung |
|---:|---|---|---|
| 1 | Playwright-E2E-Suite (zwölf feste Berechnungen, alle vier Rechenarten) | ja | ohne Einschränkungen |
| 2 | Genau ein korrelierter Trace pro Durchlauf inkl. TraceID-Wechsel | ja | ohne Einschränkungen |
| 3 | Traces, Metriken, Logs per OTLP (Fachdaten, Health DB/MQ, Nginx, pg_otel) | ja | ohne Einschränkungen |
| 4 | Dokumentation vollständig (Ziel, Plan, Konzept, ADRs, Architektur/Zeichnungen, Prozesse, Komponenten, Datenfluss, Security/Threat-Model) | ja | Freigabe durch documenter und chronicler (Runde 4) |
| 5 | Keine offenen Hinweise, Prüfpunkte oder Findings | ja | bekannte Auflagen als nicht einschränkend bewertet |
| 6 | Dokumentationsbewertung durch `documenter` und `chronicler` freigegeben | ja | FREIGABE von documenter und chronicler, Voten in TASK-26 |
| 7 | Menschlicher Testlauf inkl. TraceID-Prüfung in oteltui | ja | menschlicher Testlauf durch Sascha |
| 8 | Checkliste abgearbeitet, Ergebnis in TASK-26 kommentiert | ja | Entscheidungstabelle ausgefüllt, Kommentar in TASK-26 |

| Ergebnis | Name | Datum | Anmerkungen und Funde |
|---|---|---|---|
| abgenommen | Sascha | 2026-12-18 | ohne Einschränkungen |

Offene Punkte und Funde werden als eigene Anmerkung oder im
Task benannt, nicht stillschweigend übergangen. Die bei der
Abnahme am 2026-12-18 festgehaltenen Auflagen wurden als
nicht einschränkend bewertet; `TASK-26` ist mit der Abnahme
geschlossen.

## Bekannte Auflagen und Umgebungsbedingungen

- **Collector ohne Healthcheck (bekannte, bewusst akzeptierte Auflage):**
  In `podman-compose.yml`
  ist für den `otel-collector` kein Healthcheck definiert.
  `scripts/stack-up.sh` kann deshalb Exit `0` melden, obwohl
  der Collector crashloopt. Die `health_check`-Extension des
  Collectors lauscht auf `:13133`; sie als Container-
  Healthcheck zu nutzen, bleibt eine offene Verbesserung. Bei der
  Abnahme am 2026-12-18 wurde der Punkt als nicht einschränkend
  bewertet („ohne Einschränkungen").
- **Bats-Test ist umgebungsabhängig:**
  `toggle-otel-debug.sh schaltet otel_mcp-Exporter sauber ein
  und aus` ist rot, wenn in der Umgebung ein fremder
  Collector-Container läuft, weil der Live-Reload diesen
  Container trifft. Nach Bats-Läufen den Toggle-Zustand prüfen
  (`scripts/toggle-otel-debug.sh status`) und bei Bedarf
  zurücksetzen (`off`).
- **Span-Differenz 94 vs. 13 ungeklärt (bekannte, bewusst akzeptierte
  Auflage):** Im Erstlauf 2026-12-17
  meldet der Collector 94 vom Receiver `otlp/pg` angenommene, aber nur 13
  vom Exporter `otlp` versandte Spans. Dass angenommen größer als versandt
  ist, ist qualitativ erwartbar (`filter/drop_healthz` verwirft
  Health-Spans, der Batch-Exporter zählt zeitversetzt); die konkrete
  Differenz ist aus den vorliegenden Rohdaten nicht belegbar. Bei der
  Abnahme am 2026-12-18 wurde sie als nicht einschränkend bewertet
  („ohne Einschränkungen")
  ([Nachweis](nachweise/t26-abnahme-technisch.txt), Abschnitt 3a).
- **Health-Metrik-Block 3c ohne datierten Lauf (bekannte, bewusst
  akzeptierte Auflage):** Die Werte
  (postgresql 707, redis 223) stammen aus einem nicht gekennzeichneten Lauf
  und stimmen mit keinem der datierten Läufe überein; sie sind weder einem
  Datum noch einem Git-Stand zuzuordnen. Der Block ist damit nicht
  reproduzierbar belegt; bei der Abnahme am 2026-12-18 wurde er als nicht
  einschränkend bewertet („ohne Einschränkungen")
  ([Nachweis](nachweise/t26-abnahme-technisch.txt), Abschnitt 3c).
- **`taplo` nicht überall im `PATH`:** In manchen
  Shell-Umgebungen ist `taplo` nicht direkt aufrufbar; die
  Hooks lösen es über `HOME/.local/bin` bzw. `HOME/.cargo/bin`
  auf. Ohne `taplo` im `PATH` entfallen die direkten
  `taplo`-Prüfungen der Checkliste.

## Nach der Abnahme

- [x] Entscheidung sowie Name und Datum stehen als Kommentar
  in `TASK-26` (Format: `Menschliche Abnahme: <Name>, <Datum>`).
- [x] Die Gate-Voten (`documenter`, `chronicler`) sind als
  Kommentare in `TASK-26` festgehalten.
- [x] `TASK-26` wird erst nach der menschlichen Entscheidung
  von der zuständigen Lane geschlossen.
- [x] Der Stack ist bei Bedarf mit `scripts/stack-down.sh`
  heruntergefahren (inkl. `--volumes` für einen sauberen
  Abbau).
