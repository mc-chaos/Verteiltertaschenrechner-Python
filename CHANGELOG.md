# Changelog

Alle nennenswerten Änderungen an diesem Projekt werden in dieser Datei dokumentiert.

Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/)
und das Projekt folgt [Semantic Versioning](https://semver.org/lang/de/).

## [Unreleased]

### Changed

- Der OTLP-Ingest-Pfad erzeugt beim Hochladen von Browser-Spans keine
  Selbst-Tracing-Spans: FastAPI schließt `/otel/**` von Server-Spans aus,
  die Collector-Weiterleitung unterdrückt `httpx`-Client-Spans und Nginx-Tracing
  ist für den Pfad abgeschaltet.
- Nginx instrumentiert den OTLP-Ingest-Pfad nicht mehr und leitet dort
  `traceparent`/`tracestate` nicht weiter. Andere Pfade unter `/otel/` liefern
  unmittelbar HTTP `404`, ohne auf `location /` zurückzufallen oder Nginx-Spans
  zu erzeugen.
- Das Nginx-Gateway begrenzt `/api/` auf `30r/s` mit `burst=60 nodelay` und
  antwortet bei Überschreitung mit HTTP `429`; das OTLP-Limit bleibt separat.
- Der Backend-Worker begrenzt parallele Ausführungen standardmäßig auf 16 und
  die Zahl angenommener laufender Tasks auf 128. Bei voller Warteschlange
  antwortet das Backend mit HTTP `503` und einem SOAP-`soapenv:Server`-Fault.
- Der `otel-collector` wird explizit als UID/GID `10001:10001` gestartet.
- Die Collector-Konfiguration wird als Verzeichnis schreibgeschützt eingebunden,
  damit atomare Host-Dateiänderungen auch im laufenden Container sichtbar sind.
- Der Secret-Scan prüft gestagte Zuweisungen auf echte Werte einschließlich
  32-stelliger hexadezimaler Secrets und lässt Platzhalter sowie `$VAR`- und
  `${...}`-Referenzen beim Zuweisungsmuster zu.

### Added

- Projekt-Fundament mit `.gitignore`, `.editorconfig`, `config/env-template` und
  `pyproject.toml`.
- Kanonische Python-3.12-Umgebung (`.venv`) mit reproduzierbarem `uv.lock`.
- Autohook-Git-Hooks unter `.githooks/`: `pre-push`-Schutz für `main`,
  Conventional-Commit-Prüfung und lokale Qualitätsschranken.
- `scripts/doctor.sh` zur Prüfung von Git-Wurzel, `.venv`, Konfiguration, Hooks,
  Backlog und Werkzeugen.
- Governance-Dokumentation: `AGENTS.md`, `README.md`, `docs/index.md`,
  Themen-Shards, ADRs und Agent-Memory-Wiki.
- Initialisiertes `backlog/`-Projekt mit den Tasks TASK-1 bis TASK-6.
- Gemeinsamer Domänen-Kern mit `Decimal`-Arithmetik, Pydantic-Modellen,
  SOAP-1.1-Serialisierung (WSDL 1.1) und OTel-Helfern.
- SOAP-Backend mit WSDL-Endpunkt, asynchronem Worker, DB-vor-MQ-Reihenfolge und
  PostgreSQL-Init inklusive Least-Privilege-Rolle `otel_monitor`.
- Frontend-Gateway mit REST-API, asynchronem SOAP-Client, Redis-Stream-Abruf,
  Historien-Reader, OTLP-HTTP-Weiterleitung und Readiness inklusive
  Collector-Zählern.
- Zweigeteilte WebUI (Eingabe oben, letzte zehn Berechnungen unten) auf
  gehärtetem, unprivilegiertem Nginx mit OTel-Modul.
- Vollständiger 7-Container-Stack (`podman-compose.yml`) mit strikter
  `edge_net`/`core_net`-Segmentierung, Container-Härtung, Healthchecks und
  `otel-collector` → `oteltui`-Pipeline.
- Stack-Skripte `scripts/stack-up.sh`, `scripts/stack-down.sh` und
  `scripts/run-e2e.sh` inklusive Secret-Fail-fast, `--init-local-secrets`,
  Health-Timeout und deterministischem Auf-/Abbau.
- Integrations-Suite für den asynchronen SOAP/DB/MQ-Fluss und die durchgehende
  OTel-`trace_id` inklusive Span-Link.
- Playwright-E2E-Suite gegen den einzigen Loopback-Port mit
  `/usr/bin/chromium-browser` und projektlokalem Profil unter `tmp/`.
- `filter/drop_healthz` in der Trace-Pipeline, der `/healthz`-Spans einschließlich
  der ASGI-Unterspans `GET /healthz http send` verwirft.
- `scripts/reload-otel-collector.sh` zum Validieren der Konfiguration im
  laufenden Container und anschließenden Live-Neuladen per `SIGHUP` ohne
  Container-Neustart.

<!--
Vorlage für kommende Einträge:

## [0.1.0] - JJJJ-MM-TT
### Added
- ...
### Changed
- ...
### Fixed
- ...
-->
