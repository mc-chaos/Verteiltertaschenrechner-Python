# Verteilter Taschenrechner (Python)

Ein vollständig containerisierter, selbstgeschlossener verteilter Taschenrechner als
Referenz- und Testprojekt für Spec-Driven Development, isolierte Git-Worktrees und
durchgängige OpenTelemetry-Instrumentierung.

Die Anwendung besteht aus fünf Fachkomponenten (`webui`, `frontend`, `backend`, `db`,
`mq`) sowie einem Observability-Stack (`otel-collector`, `oteltui`). Einziger zum Host
exponierter Port ist die WebUI auf `http://localhost:8080`.

## Architektur in einem Satz

Die WebUI reicht JSON per HTTP an das `frontend` weiter; das `frontend` übergibt die
Berechnung asynchron per SOAP 1.1 an das `backend`, das zuerst in PostgreSQL
persistiert und das Ergebnis danach über Redis Streams bereitstellt. Das `frontend`
liest das Ergebnis ab und liefert es an die WebUI zurück; alle Schichten senden
Telemetrie an den internen `otel-collector` und `oteltui`.

## Schnellstart (Entwicklung)

```bash
# 1. Umgebung prüfen (Python 3.12, Hooks, Backlog, Werkzeuge)
scripts/doctor.sh

# 2. Hooks installieren
bash .githooks/autohook.sh install

# 3. Python-Abhängigkeiten synchronisieren
uv sync

# 4. Tests der Basis (ohne Container, ohne Netzwerk)
.venv/bin/pytest tests/unit tests/integration -v
bats tests/unit/test_doctor_and_hooks.bats
```

## Kompletter Container-Stack

```bash
# 1. Stack starten; beim ersten Mal werden lokale Zufalls-Secrets erzeugt.
scripts/stack-up.sh --init-local-secrets

# 2. Oberflaeche im Browser: http://localhost:8080
#    Telemetrie live verfolgen:
podman attach calc-oteltui

# 3. Browser-E2E-Suite inklusive Auf-/Abbau des Stacks:
scripts/run-e2e.sh

# 4. Stack inklusive Datenbank-Volume sauber abbauen:
scripts/stack-down.sh --volumes
```

`scripts/stack-up.sh` bricht fail-fast ab, wenn `config/local-secrets.conf`
fehlt oder noch Platzhalter enthaelt. Die Datei ist git-ignoriert und wird mit
`chmod 600` angelegt. `scripts/run-e2e.sh` startet den Stack frisch, fuehrt die
Playwright-Suite gegen `http://localhost:8080` aus und baut ihn per `trap`
wieder ab (mit `--keep-up` bleibt er stehen).

Der Stack besteht aus sieben Containern. `edge_net` enthaelt ausschliesslich
`webui` und `frontend`; `core_net` enthaelt `frontend`, `backend`, `db`, `mq`,
`otel-collector` und `oteltui`. Einziger zum Host exponierter Port ist die
WebUI auf Loopback (`${LOOPBACK_BIND}:${WEBUI_PORT}:8080`).

Der Collector filtert `/healthz`-Traces einschließlich der ASGI-Unterspans
heraus. Nach Änderungen an seiner Konfiguration lässt sie sich mit
`scripts/reload-otel-collector.sh` validieren und live neu laden, ohne den
Container neu zu starten. Einzelheiten stehen in
[`docs/observability.md`](docs/observability.md#collector-konfiguration-neu-laden).

Für temporäres Trace-Debugging kann der standardmäßig deaktivierte
`otel-mcp`-Exporter umgeschaltet werden:

```bash
scripts/toggle-otel-debug.sh on
scripts/toggle-otel-debug.sh status
scripts/toggle-otel-debug.sh off
```

Bei laufendem Collector lädt das Skript die Änderung nach der Validierung per
`SIGHUP` live nach. Weitere Details:
[Debugging mit `otel-mcp`](docs/observability.md#debugging-mit-otel-mcp).

## Projektstruktur (Auszug)

```text
.
├── .githooks/        # Autohook-Dispatcher und versionierte Hooks
├── AGENTS.md         # Verbindliche Projektregeln
├── CHANGELOG.md      # Keep a Changelog
├── config/           # env-template (versioniert) + lokale Secrets (ignoriert)
├── docs/             # Dokumentations-Index und Themen-Shards
├── scripts/          # doctor.sh, stack-up.sh, stack-down.sh, run-e2e.sh
│                     # reload-otel-collector.sh, toggle-otel-debug.sh
├── tests/            # Unit-, Integrations- und E2E-Tests
├── backlog/          # Aufgabenverwaltung
├── pyproject.toml    # Projektmetadaten, ruff, pyright, pytest
└── uv.lock           # Reproduzierbare Python-3.12-Umgebung
```

## Dokumentation

Beginne bei [`docs/index.md`](docs/index.md). Von dort führen Links zu
[`docs/PROJECT.md`](docs/PROJECT.md) und den Themen-Shards für Prinzipien,
Workflow, Qualität, Sicherheit, Aufgabenverwaltung, Architektur und Observability.
Die freigegebene Spezifikation liegt unter
[`docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md`](docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md).

## Status

Die Tasks 1–6 sind umgesetzt: Projekt-Fundament und Governance, gemeinsamer
Domänen-Kern, SOAP-Backend, Frontend-Gateway, WebUI sowie der vollständige
Podman-Compose-Stack mit Observability und Playwright-E2E-Suite. Details im
[`CHANGELOG.md`](CHANGELOG.md).
