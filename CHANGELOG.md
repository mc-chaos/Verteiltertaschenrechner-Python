# Changelog

Alle nennenswerten Änderungen an diesem Projekt werden in dieser Datei dokumentiert.

Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/)
und das Projekt folgt [Semantic Versioning](https://semver.org/lang/de/).

## [Unreleased]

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
