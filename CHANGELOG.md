# Changelog

Alle nennenswerten Änderungen an diesem Projekt werden in dieser Datei dokumentiert.

Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/)
und das Projekt folgt [Semantic Versioning](https://semver.org/lang/de/).

## [Unreleased]

### Added

- M2 „OpenAI Routing“ als ausdrücklich autorisierte Baseline-Ausnahme gemäß
  Entscheidung `decision-1`; M3–M9 bleiben unverändert.

- Restart v2, WebUI und Nginx (TASK-62): statische, zweigeteilte Oberfläche
  mit Login, rollenabhängiger Historie und Admin-Nutzerverwaltung für Anlegen,
  Rollenwechsel, Aktivieren/Deaktivieren und Löschen. Browser-Aufrufe tragen
  `traceparent`; Berechnungen exportieren Browser-Traces, Metriken und Logs
  über OTLP. Die Nginx-Konfiguration ergänzt TLS auf Port `8080`,
  Sicherheitsheader und CSP, API-/OTLP-Grenzen sowie die Weiterleitung der
  OTLP-Pfade an das Frontend-Gateway. Die Integration in Compose, Container
  und Collector sowie die E2E-Abnahme folgen in TASK-63.

- Restart v2, Frontend-Berechnungs-API und OTel-Gateway (TASK-61):
  `POST /api/calculate` leitet Aufträge mit einem `aud=backend`-Token per gRPC
  weiter und liest das Ergebnis aus Redis Streams; Historie und Einzelabruf
  wenden die rollenabhängigen Sichtbarkeitsregeln an. Das Frontend leitet
  Browser-OTLP über sessiongeschützte `/otel/v1/{traces,metrics,logs}`-Pfade
  mit `aud=otlp-collector` weiter. Die Laufzeit baut fehlende gRPC-, Redis-,
  PostgreSQL- und OTel-Dienste aus den Settings.

- Restart v2, Frontend Auth-BFF (TASK-60): Login/Logout und Session-Endpunkte
  mit CSRF-Schutz, Admin-Nutzerverwaltung, Argon2id-Passwort-Hashing und
  idempotentem Startnutzer-Seed. Migration `002_users_and_sessions.sql` legt
  Nutzer und Sessions mit Constraints an. Das Frontend stellt RS256/JWKS-
  Signaturen, Workload-Tokens per Client-Credentials und RFC-8693-Token-
  Exchange für calcops bereit. Rate-Limits begrenzen Login auf 5 Versuche je
  60 Sekunden und Token-Exchange-Minting auf 30 je 60 Sekunden pro Subjekt.

- Restart v2, erster Neuentwicklungs-Increment (TASK-54): gemeinsamer
  Decimal-Kern in `services/shared/decimal_math.py` (`parse_operand`,
  `compute_result`, `format_decimal_fixed`, `format_utc_timestamp`) und
  CalcOps-Service in `services/calcops/` (`CalcopsSettings`,
  `create_calcops_app`) gemäß
  [calcops-Spezifikation](docs/superpowers/specs/2026-12-09-calcops-design.md):
  `POST /compute`, `GET /healthz`, Fehlerhülle mit `INVALID_INPUT` und
  `DIVISION_BY_ZERO`, OTel-Span `calculator.compute`, Counter
  `calculator.calcops.computations` und Histogramm
  `calculator.calcops.compute.duration`. Laufzeitabhängigkeiten (FastAPI,
  uvicorn, httpx, OpenTelemetry), pytest-asyncio sowie 109 neue Unit-Tests;
  RED-Nachweis unter `docs/nachweise/task-54-red.txt`.

- Restart v2, Backend-Dispatch (TASK-55): `CalcDispatchSettings` liest
  Endpunkte und Retry-Limit aus der Umgebung; `HttpCalculationClient` leitet
  Berechnungen per HTTP an den Operator-Endpunkt weiter. Der Client verwendet
  Phasen-Timeouts mit einer Obergrenze von 1,2 s und wiederholt bei
  Transportfehlern, Timeouts und 5xx-Antworten, nicht bei 4xx-Antworten.
  Fehler werden als `CalculationUnavailableError` gemeldet. Umsetzung gemäß
  [calcops-Spezifikation](docs/superpowers/specs/2026-12-09-calcops-design.md),
  29 neue Unit-Tests; RED-Nachweis unter
  `docs/nachweise/task-55-red.txt`.

- Restart v2, gemeinsame Modelle und gRPC-Proto-Vertrag (TASK-56):
  `SubmitCalculationCommand` validiert UUID, Operator und Decimal-Operanden
  einschließlich Division-durch-Null-Prüfung. Das Proto-Schema definiert
  `calculator.CalculatorService.SubmitCalculation` mit Request- und
  Response-Feldern gemäß [ADR-013](docs/adr/ADR-013-grpc-statt-soap.md);
  die generierten Python-Stubs sind eingecheckt. `grpcio` und `protobuf` sind
  Laufzeitabhängigkeiten, `grpcio-tools` ist eine Dev-Abhängigkeit. 48 neue
  Unit-Tests; RED-Nachweis unter `docs/nachweise/task-56-red.txt`.

- Restart v2, DB- und Result-MQ-Bausteine (TASK-57): Migrationen legen die
  `calculations`-Basistabelle an, ergänzen Eigentümer und Status, setzen
  Eigentümerspalten auf `NOT NULL` und entfernen den ungenutzten
  `created_at`-Index. `apply_migrations` führt Migrationen mit
  SHA-256-Prüfsummen, Advisory-Lock und Historie in `schema_migrations` aus.
  Die Hilfen `current_traceparent` und `sql_with_traceparent` liefern den
  aktiven `traceparent` beziehungsweise ergänzen damit SQL;
  `reset_stateless_pg_connection` führt bei aktiver Transaktion ein
  `ROLLBACK` auf der PostgreSQL-Verbindung aus. `CalculationRecord` und
  `CalculationRepository.insert_calculation`
  speichern Berechnungsergebnisse;
  `ResultStreamPublisher` veröffentlicht Erfolgs- und Fehlerereignisse unter
  `calc:result:<id>` mit `MAXLEN 1` und 60 Sekunden TTL. `asyncpg` und `redis`
  sind Laufzeitabhängigkeiten.

- Restart v2, Backend-App und Worker (TASK-58): `create_backend_app` stellt
  `GET /healthz` mit paralleler PostgreSQL-/Redis-Prüfung bereit (HTTP `200`
  bei Bereitschaft, sonst `503`) und startet den gRPC-Servicer
  `calculator.CalculatorService/SubmitCalculation`. Der injizierbare
  Auth-Validator bildet Ablehnung auf `UNAUTHENTICATED` beziehungsweise
  `PERMISSION_DENIED` ab; nach erfolgreicher Authentifizierung liefern
  ungültige Requests `INVALID_ARGUMENT`. Überlast liefert `UNAVAILABLE` mit
  `RetryInfo` von 5 s, Schedulerfehler liefern `INTERNAL`. Angenommene Requests
  antworten mit `accepted`. `CalculationWorker`
  führt Dispatch, DB-Persistenz und danach MQ-Publish aus, begrenzt
  standardmäßig die Parallelität auf 16 und Pending-Aufträge auf 128. Der Worker
  stellt den OTel-Kontext wieder her und veröffentlicht bei Dispatch-/DB-Fehlern
  `publish_error` mit `Berechnung fehlgeschlagen`. Die Telemetrie ergänzt den
  Span `calculator.dispatch` mit `calculation.id`, `calculation.operator` und
  `calculation.service`, den Counter `calculator.backend.calculations`, das
  Histogramm `calculator.backend.compute.duration` sowie
  `HTTPXClientInstrumentor`. `BackendSettings.from_env` liest
  `BACKEND_GRPC_PORT` (Standard `50051`), `WORKER_MAX_CONCURRENCY`,
  `WORKER_MAX_PENDING`, die `POSTGRES_*`- und `REDIS_*`-Variablen sowie
  `OTEL_SERVICE_NAME` und `OTEL_EXPORTER_OTLP_ENDPOINT`. Der
  `FailClosedAuthValidator` weist bis TASK-59 jede Anfrage ab.
  `opentelemetry-instrumentation-httpx` ist Laufzeitabhängigkeit.

- Backend-JWKS-Authentifizierung (TASK-59): `create_backend_app` verwendet
  standardmäßig `JwksAuthValidator` statt des fail-closed-Platzhalters. Der
  Validator prüft RS256-Signatur, Pflicht-Claims, Issuer, Audience,
  `typ=at+jwt` und die Rollen `admin`/`user` gegen die JWKS; Schlüssel werden
  nach `kid` gecacht und bei unbekanntem `kid` höchstens einmal je
  30-Sekunden-Cooldown nachgeladen. `AUTH_JWKS_URL` (Standard
  `http://frontend:8000/auth/jwks`) und `AUTH_ISSUER` (Standard
  `http://frontend:8000`) konfigurieren den Abruf und erwarteten Issuer. Die
  App lädt die JWKS nicht beim Start vor; der erste Abruf erfolgt bei der
  ersten Token-Prüfung.

- Abgleich mit `_tpl_Project` (TASK-51): `AGENTS.md` an die Template-Struktur
  angeglichen (Abschnitte 0–6 mit deutschen Abschnittsüberschriften,
  Rechte- und Schreibhoheitsregeln, Backlog- und Worktree-Regeln,
  E2-Sync-/Push-Regel, Python-/uv-/Podman-Projektbezug, Projektstart-Marker,
  Gates inklusive Skill-Review und Dokumentations-Checks). Die
  Orchestrator-Rechtebeschreibung in `AGENTS.md`, `docs/workflow.md` und
  `docs/agents.md` ist an die native Allowlist in `opencode.jsonc`
  angeglichen; TASK-50-Referenzen (`docs/skills-review.md`, `CLAUDE.md`,
  `.opencode/plugins/bus-watcher/`) sind eingearbeitet.

- Abgleich mit `_tpl_Project` (TASK-50): 73 fehlende Template-Skills nach
  `.agents/skills/` übernommen und die fehlende `LICENSE` von
  `secrets-management` ergänzt (88 Skills, 84 Lock-Einträge). Neues
  Skill-Review-Register `docs/skills-review.md` und Prüfskript
  `scripts/skills-review-check.sh`; `CLAUDE.md` und das Bus-Watcher-Plugin
  `.opencode/plugins/bus-watcher/` übernommen.

- `documenter` und `chronicler` gemäß Freigabe des Menschen wieder in
  `opencode.jsonc` und im Top-Level `agents` von
  `.opencode/oh-my-opencode-slim.json` konfiguriert (gemeinsame
  Skill-Allowlist mit acht Skills). Für die geänderte `.opencode`-
  Konfiguration ist ein Host-Reload erforderlich.

- Abgleich mit `_tpl_Project` (TASK-49): neue `pre-commit`-Hooks
  `020-hygiene`, `030-secret-scan`, `040-typos`, `050-markdown-links`,
  `070-project-start`, `080-backlog-worktree` und `090-main-commit-guard`,
  `pre-push`-Hooks `020-tag-version-consistency`, `030-uv-lock-check` und
  `040-conventional-commits-range` sowie `post-checkout`/`post-merge`
  `010-uv-sync`. Neue Skripte `scripts/check-docs.sh`,
  `scripts/backlog-hygiene.sh`, `scripts/normalize-markdown.sh` und
  `scripts/lib/project-start-checks.sh`; Projektstart-Marker unter
  `docs/projekt-start/` (13 Punkte plus `milestone-m1`-Waiver). Neue
  Tool- und GitHub-Dateien `.markdownlint.yaml`, `.megalinter.yaml`,
  `.github/PULL_REQUEST_TEMPLATE.md`, `.github/copilot-instructions.md`,
  `.cursorrules` und `SECURITY.md`.

- Abgleich mit `_tpl_Project` (TASK-48): die zwölf fehlenden Doku-Dateien
  (`agents.md`, `best-practices-code-dokumentation.md`, `communication.md`,
  `lsp.md`, `post-finish.md`, `project-start.md`, `robotframework-atdd.md`,
  `SPECS.md`, `suggested_skills.md`, `testing.md`, `threat-model.md`,
  `tools.md`) sowie die 21 Vorlagen unter `docs/templates/` übernommen, an
  Python/Podman angepasst und in `docs/index.md` verlinkt.
  `docs/skills-review.md` folgt mit TASK-50.

- Neuer `pre-commit`-Hook `090-main-commit-guard` blockiert direkte Commits
  auf lokalem `main`; Merge-Commits aus `git merge` bleiben erlaubt.

- Authentifizierungs-Spezifikation für Multi-User-Betrieb (Session-BFF,
  lokaler RS256-Token-Aussteller, Rollen `admin`/`user`, per-User-Historie)
  mit [ADR-009](docs/adr/ADR-009-lokale-session-auth-und-token-aussteller.md),
  [ADR-010](docs/adr/ADR-010-session-store-postgresql.md) und
  [PDR-001](docs/pdr/PDR-001-auth-rollen-und-per-user-historie.md); siehe
  [Spezifikation](docs/superpowers/specs/2026-12-15-auth-multiuser-design.md).

- Multi-User-Authentifizierung umgesetzt: Login/Session/Logout mit CSRF im
  Frontend (BFF), Argon2id-Passwort-Hashing, Rollen `admin`/`user` mit
  per-User-Historie und Admin-Nutzerverwaltung. Das Frontend stellt
  kurzlebige RS256-Tokens mit je einer Audience aus und veröffentlicht die
  JWKS unter `GET /auth/jwks`; `backend` und `calcops` prüfen die Tokens als
  Resource Server, der Aufruf Backend → calcops nutzt einen Token-Exchange.
  Details: [`docs/auth.md`](docs/auth.md).

- OTLP-Authentifizierung: Die Sender holen Workload-Tokens am Frontend, und
  der Collector prüft die OTLP-Eingänge per OIDC-Authenticator
  (`aud=otlp-collector`) und terminiert TLS. Der `otlp/pg`-Eingang für
  `pg_otel` bleibt als dokumentierte Ausnahme ohne Auth und TLS.

- Nginx-Performance-Metriken (`nginx_*`) über den `nginx`-Receiver am
  internen `stub_status` (`webui:8081/stub_status`). Dafür ist der
  `otel-collector` zusätzlich Mitglied im `edge_net`; seine OTLP-Eingänge
  `4317`/`4318` terminieren TLS und prüfen OIDC-Tokens, der `otlp/pg`-Eingang
  `4319` bleibt als dokumentierte Ausnahme ohne Auth und TLS. Die Nginx-Spans
  erreichen den Collector über den unauthentifizierten gRPC-Eingang
  `otlp/nginx` auf `4320` (nur Traces, nie am Host veröffentlicht); Nginx
  sendet dafür an das Klartext-Relay des Frontends auf `4317`
  ([ADR-012](docs/adr/ADR-012-collector-edge-net-and-otlp-tls.md)).

- GitHub-Best-Practices (TASK-25): Dependabot für `uv` und GitHub Actions
  sowie CodeQL- und Dependency-Review-Workflows unter `.github/`
  ([ADR-008](docs/adr/ADR-008-github-security-automation-und-pr-veroeffentlichung.md)).

- Abnahmevorbereitung (TASK-26): Checkliste, Entscheidungstabelle und
  technische Nachweise in [`docs/abnahme.md`](docs/abnahme.md).

- GPL-3.0-Lizenz und GitHub-Security-Automatisierung mit PR-basiertem
  Schreiben auf `origin/main` (siehe
  [ADR-008](docs/adr/ADR-008-github-security-automation-und-pr-veroeffentlichung.md)
  und [`docs/workflow.md`](docs/workflow.md)).

- Der neue `commit-msg`-Hook `060-role-write-scope` erzwingt für jeden
  Nicht-Merge-Commit einen `Role:`-Trailer und prüft gestagte Pfade gegen die
  Schreibhoheit der Rolle aus [docs/workflow.md](docs/workflow.md) Abschnitt 7.
- Vier neue gehärtete Container für die Berechnungs-Microservices
  (`calc-add`, `calc-sub`, `calc-mul`, `calc-div`) mit gemeinsamem Image und
  HTTP/JSON-Vertrag. Details stehen in
  [ADR-006](docs/adr/ADR-006-berechnungs-microservices.md) und der
  [calcops-Spezifikation](docs/superpowers/specs/2026-12-09-calcops-design.md).
- OpenTelemetry für die Berechnungsdienste ergänzt: `calculator.compute`,
  `calculator.calcops.computations` und
  `calculator.calcops.compute.duration`.
- Die fehlenden Backlog-Aufgaben TASK-18 (Pasta-Loopback) und TASK-19
  (Observability-Dokumentation) wurden nachgetragen.

### Changed

- `project-manager-backlog`-Skill auf Backlog-CLI 2.0.4 aktualisiert
  (Workroot TASK-5).

- Restart v2 (TASK-52): Projektbasis auf Governance- und Dokumentationsstand
  zurückgesetzt. `pyproject.toml` enthält nur noch Metadaten, leere
  Laufzeit-Abhängigkeiten und die Dev-Werkzeuge `pytest`, `ruff` und `pyright`;
  `uv.lock` ist entsprechend neu erzeugt. `scripts/doctor.sh` prüft die
  Python-3.12-`.venv` ohne alte Kernimporte und ohne Compose-Pflichtdatei.
  Dokumentation ist von gelöschten Service-Pfaden entkoppelt; `docs/quality.md`,
  `docs/testing.md` und `README.md` nennen die verbliebenen Workflow-Tests.

- Abgleich mit `_tpl_Project` (TASK-49): `090-main-commit-guard` ersetzt
  `020-protect-main`; `010-prevent-main-push` verwendet das Branch-Muster
  `feature/TASK-*`, `release/*` und `backlog/<JJJJ-MM-TT>`. `scripts/backlog.sh`
  löst den Haupt-Checkout über `--git-common-dir` auf; Backlog-Änderungen
  laufen ausschließlich im Haupt-Checkout auf `backlog/<datum>` und werden
  durch `080-backlog-worktree` geschützt. `scripts/doctor.sh` vereint die
  Template-Prüfungen mit den Python-3.12- und Werkzeugprüfungen des Projekts;
  die Schreibhoheit für `governance` umfasst die neuen GitHub-/Cursor-Dateien.
- Neues Sync- und Push-Verfahren (Ticket `E2-2026-12-28-SYNC-REGEL`): Der lokale
  `main` wird spätestens zum Abschluss eines Epics oder Meilensteins mit
  `origin/main` synchronisiert; vor dem Start eines neuen Meilensteins liefert
  `git fetch origin` und `git rev-list --left-right --count origin/main...main`
  `0 0`. Push ist Teil des normalen Workflows (Freigabe-Vorbehalt gestrichen);
  direkte Pushes auf `main` bleiben verboten, Änderungen gehen über Branch und
  Pull Request.

- gRPC ersetzt SOAP: Die interne Schnittstelle zwischen `frontend` und
  `backend` ist jetzt der gRPC-Service `calculator.CalculatorService` mit dem
  RPC `SubmitCalculation` (protobuf, Port `50051`). WSDL-Endpunkt,
  SOAP-Fault-Katalog und die XML-Verarbeitung entfallen; das Backend behält
  seinen HTTP-Health-Endpunkt auf `8001`. Details:
  [ADR-013](docs/adr/ADR-013-grpc-statt-soap.md).
- Das Projekt wird als öffentliches GitHub-Repository veröffentlicht; die
  Integration bleibt lokal, nur `main` wird veröffentlicht. Details:
  [ADR-007](docs/adr/ADR-007-oeffentliches-github-repository.md).
- Das Backend berechnet nicht mehr selbst, sondern leitet Berechnungen per
  HTTP/JSON an den zuständigen Dienst weiter. Der Client wiederholt Transportfehler,
  Zeitüberschreitungen und `5xx` mit höchstens drei Versuchen und einem
  Zeitbudget von höchstens `4,5 s`; `4xx` wird nicht wiederholt. Die Reihenfolge
  Berechnung → Datenbank → MQ bleibt bestehen. Der Backend-Span
  `calculator.dispatch` ergänzt die bestehenden, unveränderten
  Backend-Metriknamen. Details: [ADR-006](docs/adr/ADR-006-berechnungs-microservices.md)
  und [Spezifikation](docs/superpowers/specs/2026-12-09-calcops-design.md).
- TASK-Verweise in README und CHANGELOG verwenden nun die Backlog-IDs; die
  Zuordnung zwischen Branch- und Backlog-IDs ist in
  `docs/task-management.md` dokumentiert.
- `scripts/stack-up.sh --init-local-secrets` ergänzt fehlende lokale Secrets um
  die Seed-Passwörter für `admin`, `user1` und `user2` und bricht ab, wenn
  danach ein Pflicht-Key fehlt. Beim Stack-Start werden TLS-Zertifikate nur bei
  mindestens 48 h Restlaufzeit wiederverwendet, sonst erneuert; neu erzeugte
  Zertifikate gelten 30 Tage.

### Removed

- Restart v2 (TASK-52): Software-Artefakte des bisherigen Taschenrechners
  entfernt: `services/**`, `podman-compose.yml`, `.dockerignore`, die
  Betriebsskripte `scripts/stack-up.sh`, `scripts/stack-down.sh`,
  `scripts/db-test.sh`, `scripts/run-e2e.sh`, `scripts/run-robot.sh`,
  `scripts/toggle-otel-debug.sh`, `scripts/reload-otel-collector.sh` sowie die
  Software-Tests unter `tests/integration/`, `tests/e2e/`, `tests/robot/`,
  `tests/unit/test_*.py` und `tests/unit/test_stack_up_secrets.bats`; die
  OTel-/Toggle-Tests in `tests/unit/test_doctor_and_hooks.bats` sind entfernt.
  Spezifikationen, ADRs/PDRs, Backlog und Workflow-Infrastruktur bleiben
  erhalten; die neue Baseline prüft `tests/unit/test_docs_baseline.py`.

## [0.1.0] - 2026-12-06 — Milestone 1

### Changed

- TASK-14 reduziert Observability- und Datenpfad-Overhead: Browser-Spans einer
  UI-Interaktion werden gemeinsam in einem OTLP-POST übertragen; Datenbank-,
  Redis- und Collector-Readiness laufen parallel. Pool-Verbindungen werden nur
  bei offener Transaktion zurückgesetzt, `XADD` und `EXPIRE` laufen zusammen in
  einer Redis-Pipeline, und FastAPI lässt `receive`-/`send`-Spans aus.
- Nginx verhindert durch gezielte Cache-Regeln, dass Browser beim Neuladen einen
  veralteten `otel-traceparent`-Wert aus der HTML-Seite wiederverwenden:
  `/` und `/index.html` erhalten `no-store, no-cache, must-revalidate`,
  statische Assets `no-cache`; für `/api/*` und `/otel/*` wird kein
  `Cache-Control`-Header gesetzt. ETags und bedingte Last-Modified-Prüfungen
  sind für die HTML-Auslieferung deaktiviert.
- Der OTLP-Ingest-Pfad erzeugt beim Hochladen von Browser-Spans keine
  Selbst-Tracing-Spans: FastAPI schließt `/otel/**` von Server-Spans aus,
  die Collector-Weiterleitung unterdrückt `httpx`-Client-Spans und Nginx-Tracing
  ist für den Pfad abgeschaltet.
- Nginx instrumentiert den OTLP-Ingest-Pfad nicht mehr und verarbeitet dort
  keinen Trace-Kontext. Andere Pfade unter `/otel/` liefern unmittelbar HTTP
  `404`, ohne auf `location /` zurückzufallen oder Nginx-Spans zu erzeugen.
- Das Nginx-Gateway begrenzt `/api/` auf `30r/s` mit `burst=60 nodelay` und
  antwortet bei Überschreitung mit HTTP `429`; auch `/otel/v1/traces` nutzt
  separat `30r/s` mit `burst=60 nodelay`.
- TASK-11 vereinheitlicht die Trace-Korrelation in der WebUI: Der initiale
  Seitenaufruf und der DOMContentLoaded-Historienabruf teilen eine `traceId`;
  Berechnung und anschließender Historienabruf bilden Kind-Spans eines
  gemeinsamen Interaktions-Traces.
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

- TASK-16 ergänzt PostgreSQL `16.6-bookworm` um `cbandy/pg_otel`, das beim
  Image-Build aus einem festgelegten Upstream-Commit gebaut wird. PostgreSQL
  exportiert Traces und Logs als `calculator-postgresql`; SQLCommenter-
  `traceparent`-Kommentare verbinden SQL-Spans mit dem Anwendungstrace.
- TASK-15 ergänzt OTLP-Metriken und trace-korrelierte Logs für Browser,
  `frontend` und `backend`. Die WebUI bietet dafür `/otel/v1/metrics` und
  `/otel/v1/logs` neben dem Trace-Pfad an. Die Anwendungen exportieren unter
  anderem `calculator.backend.calculations`,
  `calculator.backend.compute.duration`, `calculator.frontend.requests` und
  `calculator.frontend.mq_wait.duration`; der Browser erfasst
  `webui.interaction.duration_ms`. `/api/health` meldet angenommene
  Metrikpunkte und LogRecords zusätzlich zu den Span-Zählern.
- TASK-12 ergänzt den standardmäßig deaktivierten OTLP/HTTP-JSON-Debug-Exporter
  `otlphttp/otel_mcp` und `scripts/toggle-otel-debug.sh` zum Umschalten. Bei
  laufendem Collector wird die Konfiguration validiert und per `SIGHUP` live
  neu geladen.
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
