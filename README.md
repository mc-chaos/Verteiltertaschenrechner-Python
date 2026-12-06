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

# 4. Tests der Basis
.venv/bin/pytest tests/unit -v
bats tests/unit/test_doctor_and_hooks.bats
```

Der vollständige Container-Stack wird in Task 6 ergänzt und über
`scripts/stack-up.sh` gestartet.

## Projektstruktur (Auszug)

```text
.
├── .githooks/        # Autohook-Dispatcher und versionierte Hooks
├── AGENTS.md         # Verbindliche Projektregeln
├── CHANGELOG.md      # Keep a Changelog
├── config/           # env-template (versioniert) + lokale Secrets (ignoriert)
├── docs/             # Dokumentations-Index und Themen-Shards
├── scripts/          # doctor.sh, später Stack-Skripte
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

Task 1 (Projekt-Fundament, Governance, Hooks, Python-3.12-Umgebung) ist umgesetzt.
Die fachlichen Services folgen in den Tasks 2–6. Details im
[`CHANGELOG.md`](CHANGELOG.md).
