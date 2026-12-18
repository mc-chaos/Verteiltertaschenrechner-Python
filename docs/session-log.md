# Sitzungsprotokoll

Chronologisches Protokoll der Arbeitssitzungen. Neue Einträge werden oben
ergänzt. Jeder Eintrag nennt Ziel, Ergebnis, Prüfungen und offene Punkte.

## S-005 — 2026-12-18 — Menschliche Abnahme des Gesamtprojekts

- **Ziel:** Die Abnahme des Gesamtprojekts (TASK-26) und des Auth-Meilensteins
  (TASK-27.12) durch einen Menschen abschließen.
- **Ergebnis:**
  - Sascha hat am 2026-12-18 abgenommen; die Entscheidungstabelle in
    [`abnahme.md`](abnahme.md) lautet „abgenommen … ohne Einschränkungen".
  - TASK-26 und TASK-27.12 sind geschlossen.
  - Die Pull Requests #3 und #8 sind gemergt.
- **Prüfungen:** Menschlicher End-to-End-Testlauf inklusive TraceID-Prüfung in
  `oteltui` (Schritt 7 der Abnahme-Checkliste, durch Sascha).
- **Offene Punkte:** Keine einschränkenden; die bekannten Auflagen sind in
  [`abnahme.md`](abnahme.md#bekannte-auflagen-und-umgebungsbedingungen) als
  bewusst akzeptiert dokumentiert.

## S-004 — 2026-12-18 — Auth-Meilenstein, OTLP-Absicherung und Abnahmevorbereitung

- **Ziel:** Den Auth-Meilenstein (TASK-27) bis zur Abnahme führen, die
  OTLP-Eingänge am Collector absichern, Nginx-Performance-Metriken erfassen,
  die GitHub-Best-Practices (TASK-25) umsetzen und die Abnahme (TASK-26)
  vorbereiten.
- **Ergebnis:**
  - Multi-User-Auth umgesetzt: Session/CSRF im Frontend (BFF), lokaler
    RS256-Token-Aussteller mit JWKS, Token-Exchange, `backend` und `calcops`
    als Resource Server, Admin-Nutzerverwaltung mit Startnutzer-Seed sowie
    per-User-Historie; offen ist nur die Abnahme (TASK-27.12).
  - OTLP-Authentifizierung: Workload-Tokens für die Sender, OIDC-Prüfung der
    Collector-Eingänge (gRPC 4317, HTTP 4318) gegen den Frontend-Issuer und
    TLS an diesen Eingängen. Der `otlp/pg`-Eingang auf 4319 bleibt die
    dokumentierte Ausnahme ohne Auth und TLS, weil `pg_otel` keine Tokens
    erneuern kann.
  - Nginx-Performance-Metriken (`nginx_*`) über den `nginx`-Receiver am
    internen `stub_status` (`webui:8081/stub_status`, Intervall 30 s).
  - TASK-25: Dependabot-, CodeQL- und Dependency-Review-Konfiguration unter
    `.github/`.
  - TASK-26: Abnahme-Checkliste und Entscheidungstabelle in
    [`abnahme.md`](abnahme.md) sowie technische Nachweise vorbereitet.
- **Prüfungen:** Auth-Unit- und Negativtests grün; Playwright-Suite zuletzt
  grün (8 bestanden, TASK-27.10). OTLP-Auth am Collector end-to-end belegt:
  ohne Bearer HTTP `401`, mit gültigem Token HTTP `200` (TASK-27.9.2).
- **Offene Punkte:** Abnahme des Auth-Meilensteins (TASK-27.12) und
  menschliche Gesamt-Abnahme (TASK-26) stehen aus.

## S-003 — 2026-12-06 — Milestone 1 (`v0.1.0`)

- **Ziel:** Security-Härtung (`@paladin`), einheitliche End-to-End-`traceId`
  (inkl. Nginx `$otel_trace_id`-Injektion & `Cache-Control`), schaltbarer
  `otel-mcp`-Debug-Exporter (`#Debugging otel-traces`), Trace-Based-Testing-
  Optimierungen, vollständige OTLP-Metrics & OTLP-Logs sowie `cbandy/pg_otel`
  (PostgreSQL 16) abschließen und als **Milestone 1 (`v0.1.0`)** markieren.
- **Ergebnis:**
  - Alle 16 Backlog-Tasks abgeschlossen und `Milestone 1` (`m-0`, 100 % Done)
    zugeordnet.
  - Annotierte Git-Tags `milestone-1` und `v0.1.0` auf `main` gesetzt.
  - 5-Service-Distributed-Trace (`calculator-webui-browser` → `nginx` →
    `frontend` → SOAP → `backend` → `calculator-postgresql` via `pg_otel` &
    Redis-Pipeline) inkl. OTLP-Metriken und korrelierten OTLP-Logs in `otel-tui`
    und `otel-mcp` live verifiziert (`18 ms`, `17` Spans).
- **Prüfungen:** `doctor.sh` (Exit `0`), `ruff`, `pyright` (`0 errors`),
  `shellcheck`, `yamllint`, `taplo`, Bats (`11/11`), Unit+Integration
  (`146 passed`, `-W error::DeprecationWarning`) und Playwright-E2E (`2/2 passed`).
- **Offene Punkte:** Keine — Milestone 1 vollständig erreicht.

## S-002 — 2026-12-06 — Integrations-Suite, Compose-Stack & Playwright-E2E

- **Ziel:** Task 6 umsetzen — Integrations-Suite, 7-Container-`podman-compose`-
  Stack (`edge_net`/`core_net`, `otel-collector`, `oteltui`) und
  Playwright-E2E.
- **Ergebnis:**
  - `podman-compose.yml` mit strikter Netzsegmentierung, Container-Härtung,
    Healthchecks und einzigem Loopback-Port der WebUI.
  - `services/otel/otel-collector-config.yaml` mit OTLP, PostgreSQL-/Redis-
    Receivern, `memory_limiter`/`batch` und OTLP-Export nach `oteltui`.
  - `scripts/stack-up.sh`, `scripts/stack-down.sh` und `scripts/run-e2e.sh`
    inklusive Secret-Fail-fast, `--init-local-secrets`, 90-s-Health-Timeout und
    deterministischem Auf-/Abbau per `trap`.
  - `tests/integration/test_distributed_flow_and_otel.py` koppelt echte
    Frontend- und Backend-App über ASGI, prüft WSDL, Operatoren,
    `0.1 + 0.2 == 0.3`, Division durch Null, DB-Fehler nach `202`, Top-10,
    OTLP-Limits und die durchgehende `trace_id` inklusive Span-Link.
  - `tests/e2e/test_stack_playwright.py` prüft Health, Geometrie, zwölf
    Berechnungen, Division durch Null und die Collector-Zähler über
    `/api/health`.
- **Prüfungen:** `ruff`, `ruff format --check`, `pyright`, `yamllint`,
  `shellcheck`, `otelcol-contrib validate`, `pytest tests/unit tests/integration`
  (106 bestanden) und ein vollständiger `scripts/run-e2e.sh`-Lauf mit sieben
  laufenden Containern und grünem Playwright-Test.
- **Offene Punkte:** Keine fachlichen; der Stack wird standardmäßig nach dem
  E2E-Lauf abgebaut (`--keep-up` erhält ihn).

## S-001 — 2026-12-06 — Projekt-Fundament

- **Ziel:** Task 1 umsetzen — Governance, Hooks, Python-3.12-Umgebung und
  Backlog-Initialisierung.
- **Ergebnis:**
  - `.gitignore`, `.editorconfig`, `config/env-template`, `pyproject.toml`
    angelegt.
  - Kanonisches `.venv` mit Python 3.12 über `uv lock` und `uv sync`; relatives
    Symlink im Worktree.
  - Autohook-Hooks für `pre-push`, `commit-msg` und `pre-commit` implementiert
    und installiert.
  - `scripts/doctor.sh` implementiert.
  - Governance-Dokumentation, ADRs und Agent-Memory-Wiki erstellt.
  - `backlog/` initialisiert; Tasks TASK-1 bis TASK-6 angelegt.
- **Prüfungen:** `bats`, `shellcheck`, `taplo check`, `doctor.sh` (Details im
  Task-Report).
- **Offene Punkte:** Fachliche Services folgen in den Tasks 2–6.
