# Verteilter Taschenrechner (Python)

Ein verteiltes Taschenrechner-Projekt als Referenz- und Testprojekt für
Spec-Driven Development und isolierte Git-Worktrees. Ziel ist ein vollständig
containerisierter, selbstgeschlossener Stack mit durchgängiger
OpenTelemetry-Instrumentierung für Traces, Metriken und Logs.

Der Ziel-Stack besteht aus neun Fachkomponenten (`webui`, `frontend`, `backend`,
`calc-add`, `calc-sub`, `calc-mul`, `calc-div`, `db`, `mq`) sowie einem
Observability-Stack (`otel-collector`, `oteltui`). Vorgesehener Hostzugang ist
die WebUI auf `https://localhost:8110` (`WEBUI_PORT`, Standard `8110`, TLS);
die Restart-v2-Einbindung dieses Stacks steht noch aus (TASK-63).

Öffentliches Repository: <https://github.com/mc-chaos/Verteiltertaschenrechner-Python>

> **Restart v2 (TASK-52):** Die Software-Artefakte des bisherigen
> Taschenrechners (`services/`, Stack und Software-Tests) wurden entfernt. Die
> folgenden Abschnitte beschreiben den bisherigen Stand als Historie; die
> Neuentwicklung erfolgt auf Basis der Spezifikationen unter
> [`docs/superpowers/specs/`](docs/superpowers/specs/).
> Der erste Neuentwicklungs-Increment (TASK-54) stellt den Decimal-Kern
> (`services/shared/decimal_math.py`) und den CalcOps-Service
> (`services/calcops/`) gemäß der
> [calcops-Spezifikation](docs/superpowers/specs/2026-12-09-calcops-design.md)
> wieder her. TASK-55 ergänzt den Backend-Dispatch mit einem HTTP-Client für
> die Berechnungsdienste. TASK-56 ergänzt das gemeinsame Berechnungsmodell und
> den gRPC/Protobuf-Vertrag mit generierten Stubs gemäß
> [ADR-013](docs/adr/ADR-013-grpc-statt-soap.md). TASK-57 ergänzt gemeinsame
> PostgreSQL-Migrations-, Connection-Reset- und SQLCommenter-`traceparent`-
> Hilfen sowie Backend-Module für DB-Persistenz und Redis-Result-Streams;
> TASK-58 ergänzt die Backend-App (`services/backend/app.py`) mit
> `GET /healthz` und gRPC-Servicer sowie Worker, Telemetrie und den
> injizierbaren Auth-Validator (`services/backend/worker.py`,
> `telemetry.py`, `auth.py`). TASK-59 ergänzt den Backend-Standardvalidator,
> der Dienst-Tokens gegen die JWKS prüft. TASK-60 ergänzt das Auth-BFF;
> TASK-61 ergänzt die Frontend-Berechnungs- und Historien-API sowie das
> sessiongeschützte OTel-Gateway. TASK-62 ergänzt die statische WebUI und die
> Nginx-Konfiguration mit TLS auf internem Port `8080`. Im Worktree sind
> 737 Unit-Tests grün; Ruff, Format-Check und Pyright sind ohne Befund.
> Compose-/Container-/Collector-Integration und E2E-Abnahme folgen in TASK-63;
> erst dann ist der vorgesehene Hostzugang `https://localhost:8110` in den
> Restart-v2-Stack eingebunden. Details stehen in
> [`docs/auth.md`](docs/auth.md#umsetzungsstand).

> **Hinweis zum Stack-Abschnitt:** Die folgenden Container- und E2E-Befehle
> beschreiben den früheren Stack-Stand. Die aktuelle Restart-v2-Einbindung
> folgt in TASK-63.

## Zielarchitektur

Im Ziel-Stack reicht die WebUI JSON per HTTP an das `frontend` weiter; dieses
übergibt Berechnungen per gRPC an das `backend`. Das Backend leitet sie je nach
Operator an `calc-add`, `calc-sub`, `calc-mul` oder `calc-div` weiter,
persistiert Ergebnisse in PostgreSQL und stellt sie über Redis Streams bereit.
Die Compose-/Collector-Einbindung dieses Datenflusses folgt in TASK-63.
Die UI lädt nach der Anmeldung den Verlauf und für Admins die Nutzerliste.
Berechnungsaufrufe übernehmen den Trace-Kontext und exportieren Browser-
Traces, Metriken und Logs; die Verbindung zum Collector folgt in TASK-63.

## Schnellstart (Entwicklung)

```bash
# 1. Umgebung prüfen (Python 3.12, Hooks, Backlog, Werkzeuge)
scripts/doctor.sh

# 2. Hooks installieren (dieses Repository ist bereits initialisiert;
#    git init / backlog init nur in einem noch nicht initialisierten Klon)
bash .githooks/autohook.sh install

# 3. Python-Abhängigkeiten synchronisieren
uv sync

# 4. Tests der Basis (ohne Container, ohne Netzwerk)
.venv/bin/pytest tests/unit -v
bats tests/unit/pre-commit-main-guard.bats tests/unit/autohook.bats \
  tests/unit/test_doctor_and_hooks.bats tests/unit/test_clean_tmp.bats
```

## Container-Stack (früherer Stand; Restart-v2-Integration in TASK-63)

```bash
# 1. Stack starten; fehlende lokale Secrets werden ergänzt.
scripts/stack-up.sh --init-local-secrets

# 2. Oberflaeche im Browser: https://localhost:8110 (WEBUI_PORT, Default 8110; TLS)
#    Telemetrie live verfolgen:
podman attach calc-oteltui

# 3. Browser-E2E-Suite inklusive Auf-/Abbau des Stacks:
scripts/run-e2e.sh

# 4. Stack inklusive Datenbank-Volume sauber abbauen:
scripts/stack-down.sh --volumes
```

`scripts/stack-up.sh` bricht fail-fast ab, wenn `config/local-secrets.conf`
fehlt oder noch Platzhalter enthaelt. Die Datei ist git-ignoriert und wird mit
`chmod 600` angelegt. `--init-local-secrets` ergänzt fehlende Pflicht-Keys
(einschließlich der Seed-Passwörter für `admin`, `user1` und `user2`); fehlt
danach ein Pflicht-Key, bricht der Start ab. TLS-Zertifikate unter
`tmp/otlp-tls` erneuert das Skript, wenn ihnen weniger als 48 h Restlaufzeit
bleiben (neu erzeugte Zertifikate gelten 30 Tage). `scripts/run-e2e.sh` startet
den Stack frisch, fuehrt die Playwright-Suite gegen `https://localhost:8110`
aus und baut ihn per `trap` wieder ab (mit `--keep-up` bleibt er stehen).

Der Stack besteht aus elf Containern. `edge_net` enthält `webui`, `frontend`
und `otel-collector`; der Collector hängt dort nur, um den internen
Nginx-`stub_status` unter `webui:8081/stub_status` zu scrapen. `core_net`
enthält `frontend`, `backend`, `calc-add`, `calc-sub`, `calc-mul`, `calc-div`,
`db`, `mq`, `otel-collector` und `oteltui`. Einziger zum Host exponierter Port
ist die WebUI auf Loopback (`${LOOPBACK_BIND}:${WEBUI_PORT}:8080`).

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

## Anmeldung und Rollen

Rechnen und Historie setzen eine Anmeldung über das Frontend (BFF) voraus:
`POST /api/login` prüft Benutzername und Passwort gegen den lokalen
Benutzer-Store in PostgreSQL; danach hält der Browser nur eine opake
Session-ID als `HttpOnly`-Cookie (`calc_session`) — ein Access-Token liegt
nicht im Browser-JavaScript. Es gibt die Rollen `admin` und `user`: Wer
`user` ist, sieht die neuesten 10 eigenen Berechnungseinträge; `admin` sieht
die Union der neuesten 10 Einträge je Nutzer (höchstens 30 Zeilen), und
fremde Einzelabrufe antworten einheitlich mit `404`. Zwischen den Diensten
stellt das Frontend kurzlebige RS256-Bearer-Tokens aus (JWKS unter
`GET /auth/jwks`, nur intern für Backend und calcops erreichbar). Details,
Bedrohungsmodell und Umsetzungsstand stehen in
[`docs/auth.md`](docs/auth.md).

## Projektstruktur (Auszug)

```text
.
├── .githooks/        # Autohook-Dispatcher und versionierte Hooks
├── AGENTS.md         # Verbindliche Projektregeln
├── CHANGELOG.md      # Keep a Changelog
├── config/           # env-template (versioniert) + lokale Secrets (ignoriert)
├── docs/             # Dokumentations-Index und Themen-Shards
├── scripts/          # doctor.sh und Governance-Skripte
├── tests/            # Workflow- und Baseline-Tests
├── backlog/          # Aufgabenverwaltung
├── pyproject.toml    # Projektmetadaten, ruff, pyright, pytest
└── uv.lock           # Reproduzierbare Python-3.12-Umgebung
```

## Dokumentation

Beginne bei [`docs/index.md`](docs/index.md). Von dort führen Links zu
[`docs/PROJECT.md`](docs/PROJECT.md), den Themen-Shards für Prinzipien,
Workflow, Qualität, Sicherheit, Aufgabenverwaltung, Architektur und Observability
sowie zu den Architekturentscheidungen.
Die freigegebenen Spezifikationen liegen unter
[`docs/superpowers/specs/`](docs/superpowers/specs/), darunter die
[Grundspezifikation](docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md)
und die
[Ergänzung zu den Berechnungs-Microservices](docs/superpowers/specs/2026-12-09-calcops-design.md).

## Status

Momentaufnahme vom 2026-12-29; Details stehen im [`CHANGELOG.md`](CHANGELOG.md)
und in den verlinkten Dokumenten.

- Milestone 1 (`v0.1.0`) ist abgeschlossen.
- Die Berechnungs-Microservices (TASK-20) und die GitHub-Best-Practices
  (TASK-25: Dependabot, CodeQL, Dependency Review) sind umgesetzt.
- Der Auth-Meilenstein (TASK-27) ist am 2026-12-18 abgenommen (TASK-27.12):
  Login/Session/Logout mit CSRF, Argon2id-Passwort-Hashing, Rollen
  `admin`/`user` mit per-User-Historie, Admin-Nutzerverwaltung, lokaler
  Token-Aussteller mit `GET /auth/jwks`, Token-Exchange, Bearer-Prüfung in
  `backend` (`aud=backend`) und `calcops` (`aud=calcops`, Scope `invoke`) sowie
  OTLP-Authentifizierung inklusive OIDC-Prüfung am Collector und TLS.
  Konzept und Bedrohungsmodell: [`docs/auth.md`](docs/auth.md).
- Im Restart v2 sind TASK-60, TASK-61 und TASK-62 umgesetzt: Das Frontend enthält
  Auth-BFF-Session- und Admin-Endpunkte, Passwort-Hashing, Startnutzer-Seed,
  den lokalen RS256/JWKS-Token-Aussteller, Berechnungs-/Historien-API und
  OTel-Gateway; TASK-62 ergänzt WebUI und Nginx-Quellkonfiguration. Für den
  TASK-62-Stand sind 737 Unit-Tests sowie Ruff, Format-Check und Pyright ohne
  Befund gemeldet. Compose-/Container-/Collector-Integration und
  End-to-End-Abnahme (TASK-63) stehen noch aus; siehe
  [`docs/auth.md`](docs/auth.md#umsetzungsstand).
- Das Gesamtprojekt ist am 2026-12-18 durch Sascha abgenommen
  ([`docs/abnahme.md`](docs/abnahme.md): „abgenommen … ohne Einschränkungen");
  TASK-26 ist geschlossen.
