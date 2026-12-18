# Verteilter Taschenrechner (Python) Implementation Plan

> **Hinweis:** Historischer Plan vom 2026-12-06; die aktuelle Architektur steht
> in [`architecture.md`](../../architecture.md).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Baue einen vollständig containerisierten, selbstgeschlossenen verteilten Taschenrechner (`webui`, `frontend`, `backend`, `db`, `mq` + `otel-collector`, `oteltui`) mit SOAP-1.1-Backend-Kommunikation, Single-Port-Isolierung (`edge_net`/`core_net`), durchgängigem OpenTelemetry-Tracing bis `otel-tui` und lückenloser Testpyramide (Unit, Integration, Playwright-E2E).

**Architecture:** `webui` (unprivilegiertes Nginx mit OTel-Modul) ist der einzige zum Host exponierte Container und teilt sich `edge_net` ausschließlich mit `frontend`. `frontend` (FastAPI) nimmt JSON-Anfragen entgegen, übergibt Berechnungen asynchron via SOAP 1.1 (`202 Accepted` / `<soapenv:Fault>`) an `backend` im `core_net`, wartet per `XREAD BLOCK` auf das korrelierte Ergebnis aus Redis (`mq`), liest die letzten 10 Historieneinträge aus PostgreSQL (`db`) und leitet OTLP-Signale kontrolliert an den internen `otel-collector` und `oteltui` weiter.

**Tech Stack:** Python 3.12 (`uv` `.venv`), FastAPI, Uvicorn, Pydantic v2, `httpx`, `defusedxml`, `asyncpg`, `redis.asyncio`, OpenTelemetry Python SDK + Instrumentierungen, Nginx `1.27.5-alpine-otel`, PostgreSQL `16.6-alpine`, Redis `7.4.1-alpine`, OTel Collector Contrib `0.114.0`, `otel-tui` `v0.7.6`, Pytest, Playwright (`/usr/bin/chromium-browser`), Bats, Ruff, Pyright, Autohook, `backlog`-CLI, Rootless Podman & `podman-compose`.

**Spec:** `docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md`

## Global Constraints

- **100 % Projektkapselung:** Alle Dateien, `.venv/`, `worktrees/`, Caches und temporären Daten (`TMPDIR`, `UV_CACHE_DIR`, Browser-Profile) bleiben zwingend unterhalb von `<git-root>/` (`<git-root>/tmp/`). Kein Zugriff auf externes System-Temp.
- **Rein lokaler Git- & Worktree-Workflow:** Haupt-Checkout bleibt auf `main`; Feature-Arbeit erfolgt in `<git-root>/worktrees/<slug>/` auf `feature/TASK-<nr>-<slug>` mit lokalem Merge-Gate (`git merge --no-ff`) nach grünen Checks und Review; `.githooks/hooks/pre-push/010-prevent-main-push` schützt `main`.
- **Keine Secrets / lokalen LLM-Ordner im Git (Security-Sentinel-konform):** `.claude/`, `.opencode/`, `.cursor/`, `.venv/`, `worktrees/`, `tmp/`, `config/local-secrets.conf` stehen in `.gitignore`. Versioniert wird nur `config/env-template` mit Platzhaltern; keine rohen IP-URLs oder sensitiven Systempfade in Code/Tests/Markdown.
- **Python & Pflicht-Header:** Python `3.12` in `.venv` und allen App-Containern; jedes Python- und Shell-Skript trägt den Pflicht-Header (`# Linting: ...`, `# Testing: ...`, `# Frameworks: ...`) sowie Google-Style-Docstrings; XML-Parsing ausschließlich mit `defusedxml`.
- **Fachliche Zahlen- & `0`-Regel:** Operanden in `[-1e12, 1e12]` mit max. 10 Nachkommastellen; `0` (inkl. `-0.0`) ist **nur** als `operand_b` bei `/` verboten (`422` bzw. `<soapenv:Fault>`); Ergebnisse auf max. 10 Nachkommastellen (`ROUND_HALF_UP`) in Festkomma-Notation ohne Endnullen und ohne wissenschaftliche Notation; DB-Commit (`RETURNING created_at`) erfolgt zwingend **vor** Redis `XADD`.
- **Container- & SELinux-Sicherheit:** Keine `:latest`-Tags; einziger Host-Port ist `webui` auf Loopback; `:Z` auf jedem exklusiven Bind-Mount; `no-new-privileges`, `cap_drop: [ALL]` und `read_only: true` gemäß Spec §5.1.

## Review Focus

1. **Negatives Null (`"-0"`, `"-0.00"`) als Divisor und im Ergebnis (`0 * -5`):** `"-0.0"` bei `/` muss genauso als ungültiger Divisor abgelehnt werden, und `-0.0` als Rechenergebnis wird zu `"0"` normalisiert (getestet in Task 2).
2. **Festkomma statt Exponentialschreibweise & mehr als 10 Nachkommastellen (`"100.00"`, `"0.12345678901"`):** `"100.00"` muss zu `"100"` werden (nicht `"1E+2"` durch `Decimal.normalize()`), und 11 Nachkommastellen werden mit Validierungsfehler abgelehnt statt still in PostgreSQL gerundet (getestet in Task 2).
3. **XXE- / Entity-Expansion im SOAP-Endpoint (`DOCTYPE` / `ENTITY`):** Böswillige XML-Payloads an `/ws/calculator` dürfen keine externen Entitäten auflösen oder Speicher sprengen, sondern liefern kontrolliert `SoapEnvelopeError` → `HTTP 400` SOAP-Fault (getestet in Task 2 & Task 3).
4. **DB-Ausfall nach `202 Accepted` im asynchronen Backend-Worker:** Schlägt `INSERT` fehl, schreibt der Worker ein `status="error"`-Event in `calc:result:<calculation_id>`, sodass `frontend` sofort `HTTP 502` liefert statt 5 s bis zum Timeout zu blockieren (getestet in Task 3, Task 4 & Task 6).
5. **Missbrauch des `/otel/v1/traces`-Pfads (falsche HTTP-Methode oder Body über 256 KiB):** Nicht-`POST`-Aufrufe und Payloads über 262 144 Bytes werden bereits am Gateway abgewiesen (`405` / `413`), bevor sie den internen `otel-collector` erreichen (getestet in Task 4 & Task 6).

---

### Task 1: Projekt-Fundament, Governance, Hooks, `.venv` (Python 3.12) & Backlog-Initialisierung

**Files:**
- Create: `.gitignore`, `.editorconfig`, `pyproject.toml`, `config/env-template`
- Create: `AGENTS.md`, `README.md`, `CHANGELOG.md`
- Create: `docs/index.md`, `docs/PROJECT.md`, `docs/principles.md`, `docs/workflow.md`, `docs/quality.md`, `docs/security.md`, `docs/task-management.md`, `docs/architecture.md`, `docs/observability.md`, `docs/session-log.md`
- Create: `docs/adr/index.md`, `docs/adr/ADR-001-stack-redis-streams.md`, `docs/adr/ADR-002-soap-frontend-backend.md`, `docs/adr/ADR-003-single-port-otel-gateway.md`
- Create: `docs/Agent_Memory/wiki/index.md`, `docs/Agent_Memory/wiki/log.md`
- Create: `.githooks/autohook.sh`, `.githooks/hooks/pre-push/010-prevent-main-push`, `.githooks/hooks/commit-msg/010-conventional-commits`, `.githooks/hooks/pre-commit/010-quality-checks`
- Create: `scripts/doctor.sh`
- Test: `tests/unit/test_doctor_and_hooks.bats`

**Interfaces:**
- Consumes: Freigegebene Design-Spec unter `docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md`.
- Produces:
  - `.venv/` (Python 3.12 via `uv sync` mit `uv.lock`; Pakete: `fastapi`, `uvicorn[standard]`, `pydantic`, `httpx`, `defusedxml`, `asyncpg`, `redis`, `opentelemetry-api`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-grpc`, `opentelemetry-exporter-otlp-proto-http`, `opentelemetry-instrumentation-fastapi`, `opentelemetry-instrumentation-httpx`, `opentelemetry-instrumentation-asyncpg`, `opentelemetry-instrumentation-redis`, Dev: `pytest`, `pytest-asyncio`, `playwright`, `ruff`, `pyright`).
  - Initialisiertes `backlog/` mit angelegten Tasks `TASK-1` bis `TASK-6`.
  - Ausführbares `scripts/doctor.sh` (Exit `0` bei sauberer Projektumgebung) und aktive Git-Hooks via `.githooks/autohook.sh install`.

- [ ] **Step 1: Schreibe den fehlschlagenden Bats-Test für `doctor.sh` und den `main`-Push-Schutz**

Erstelle `tests/unit/test_doctor_and_hooks.bats` (mit Pflicht-Header `# Linting: shellcheck ...`):
```bash
@test "010-prevent-main-push blockiert Push auf refs/heads/main" {
  run bash -c 'printf "refs/heads/main abc refs/heads/main 000\n" | .githooks/hooks/pre-push/010-prevent-main-push origin file:///dev/null'
  [ "$status" -eq 1 ]
}

@test "010-prevent-main-push erlaubt Feature-Branch" {
  run bash -c 'printf "refs/heads/feature/test abc refs/heads/feature/test 000\n" | .githooks/hooks/pre-push/010-prevent-main-push origin file:///dev/null'
  [ "$status" -eq 0 ]
}

@test "doctor.sh meldet gesunde Projekt-Basis" {
  run scripts/doctor.sh
  [ "$status" -eq 0 ]
}
```

- [ ] **Step 2: Führe Bats aus und prüfe, dass der Test fehlschlägt**

Run: `mkdir -p tmp && TMPDIR="$PWD/tmp" bats tests/unit/test_doctor_and_hooks.bats`
Expected: FAIL (`.githooks/...` und `scripts/doctor.sh` existieren noch nicht).

- [ ] **Step 3: Lege `.gitignore`, `.editorconfig`, `config/env-template`, `pyproject.toml` und `.venv` (Python 3.12) an**

- `.gitignore` schließt `.venv/`, `worktrees/`, `tmp/`, `config/local-secrets.conf`, `.claude/`, `.opencode/`, `.cursor/`, `.ruff_cache/`, `.pytest_cache/`, `__pycache__/` aus.
- `config/env-template` definiert Platzhalter für `LOOPBACK_BIND`, `WEBUI_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `OTEL_MONITOR_USER`, `OTEL_MONITOR_PASSWORD`, `REDIS_PASSWORD`.
- `pyproject.toml` (`name = "verteilter-taschenrechner"`, `version = "0.1.0"`, `requires-python = ">=3.12,<3.13"`) konfiguriert `ruff`, `pyright` (`venvPath = "."`, `venv = ".venv"`), `pytest` (`asyncio_mode = "auto"`, `cache_dir = "tmp/pytest_cache"`).
- Führe `TMPDIR="$PWD/tmp" UV_CACHE_DIR="$PWD/tmp/uv-cache" uv venv --python 3.12 .venv && TMPDIR="$PWD/tmp" UV_CACHE_DIR="$PWD/tmp/uv-cache" uv sync` aus.

- [ ] **Step 4: Implementiere `.githooks/`, `scripts/doctor.sh`, Governance-Doku (`AGENTS.md`, `README.md`, `CHANGELOG.md`, `docs/*`, ADRs) & `backlog`-Tasks**

- Alle Skripte nutzen `chmod u+x`, `set -euo pipefail`, Pflicht-Header und setzen `TMPDIR` auf `<git-root>/tmp`.
- Installiere Hooks mit `bash .githooks/autohook.sh install`.
- Initialisiere `backlog` im Repo und lege die 6 Plan-Tasks als nachvollziehbare Backlog-Einträge an.

- [ ] **Step 5: Prüfe Bats, Linter und `doctor.sh`**

Run: `TMPDIR="$PWD/tmp" shellcheck scripts/doctor.sh .githooks/autohook.sh .githooks/hooks/*/* && TMPDIR="$PWD/tmp" taplo check pyproject.toml && TMPDIR="$PWD/tmp" bats tests/unit/test_doctor_and_hooks.bats`
Expected: PASS (`3 tests, 0 failures`, Exit `0`).

- [ ] **Step 6: Initialer Basis-Commit auf `main` (einmaliger Bootstrap vor Worktree-Start)**

```bash
git add .
git commit -m "chore(repo): initialize governance, hooks, python 3.12 venv config, and docs"
```

---

### Task 2: Gemeinsamer Domänen-Kern — `Decimal`-Arithmetik, SOAP-1.1-Protokoll & OTel-Helfer (`services/shared/`)

**Files:**
- Create: `services/__init__.py`, `services/shared/__init__.py`
- Create: `services/shared/models.py`
- Create: `services/shared/decimal_math.py`
- Create: `services/shared/soap_protocol.py`
- Create: `services/shared/otel.py`
- Test: `tests/unit/test_decimal_math.py`, `tests/unit/test_soap_protocol.py`, `tests/unit/test_otel_helpers.py`

**Interfaces:**
- Consumes: `pydantic`, `defusedxml.ElementTree`, `opentelemetry`.
- Produces:
  - `services.shared.models`:
    - `Operator = Literal["+", "-", "*", "/"]`
    - `CalculateApiRequest(BaseModel)`: `operand_a: Decimal`, `operator: Operator`, `operand_b: Decimal` (validiert `[-1e12, 1e12]`, max. 10 Nachkommastellen, lehnt `NaN`/`Inf` sowie `operator == "/"` mit `operand_b == 0` inkl. `-0.0` mit deutschem `ValueError` ab).
    - `SubmitCalculationCommand(BaseModel)`: `calculation_id: UUID`, `operand_a: Decimal`, `operator: Operator`, `operand_b: Decimal` (gleiche Validierung).
    - `CalculationRecord(BaseModel)`: `calculation_id: UUID`, `operand_a: str`, `operator: Operator`, `operand_b: str`, `result: str`, `created_at: str`.
  - `services.shared.decimal_math`:
    - `format_decimal_fixed(value: Decimal) -> str` (quantisiert auf max. 10 Nachkommastellen `ROUND_HALF_UP`, ersetzt `-0` durch `"0"`, Festkomma ohne Endnullen und ohne Exponentialnotation).
    - `compute_result(operand_a: Decimal, operator: Operator, operand_b: Decimal) -> Decimal`.
  - `services.shared.soap_protocol`:
    - `SOAP_NAMESPACE = "http://schemas.xmlsoap.org/soap/envelope/"`
    - `CALC_NAMESPACE = "urn:verteilter-taschenrechner:soap:v1"`
    - `SOAP_ACTION_SUBMIT = "urn:verteilter-taschenrechner:soap:v1#SubmitCalculation"`
    - `class SoapEnvelopeError(ValueError)` & `class SoapClientFaultError(ValueError)`
    - `generate_calculator_wsdl(service_url: str) -> str`
    - `build_submit_request_xml(cmd: SubmitCalculationCommand) -> bytes`
    - `parse_submit_request_xml(xml_bytes: bytes) -> SubmitCalculationCommand` (nutzt `defusedxml.ElementTree.fromstring`)
    - `build_submit_response_xml(calculation_id: UUID, status: str = "accepted") -> bytes`
    - `build_soap_fault_xml(fault_code: str, fault_string: str) -> bytes`
    - `parse_submit_response_or_fault(status_code: int, xml_bytes: bytes) -> UUID` (hebt `SoapClientFaultError` bei SOAP-Fault).
  - `services.shared.otel`:
    - `configure_otel(service_name: str, otlp_grpc_endpoint: str | None, enable_export: bool = True) -> TracerProvider`
    - `current_traceparent() -> str`
    - `span_link_from_traceparent(traceparent: str) -> list[Link]`
    - `class AsyncTcpRelay`: `async def start(listen_host: str, listen_port: int, target_host: str, target_port: int) -> None` & `async def stop() -> None`.

- [ ] **Step 1: Schreibe die fehlschlagenden Unit-Tests für Arithmetik, SOAP/XXE und OTel-Helfer**

In `tests/unit/test_decimal_math.py`, `tests/unit/test_soap_protocol.py`, `tests/unit/test_otel_helpers.py`:
```python
def test_decimal_precision_and_fixed_formatting() -> None:
    req = CalculateApiRequest(operand_a="0.1", operator="+", operand_b="0.2")
    res = compute_result(req.operand_a, req.operator, req.operand_b)
    assert format_decimal_fixed(res) == "0.3"
    assert format_decimal_fixed(Decimal("100.000")) == "100"

def test_negative_zero_divisor_rejected_and_zero_result_unsigned() -> None:
    with pytest.raises(ValidationError, match="Null"):
        CalculateApiRequest(operand_a="5", operator="/", operand_b="-0.00")
    ok = CalculateApiRequest(operand_a="0", operator="/", operand_b="5")
    assert format_decimal_fixed(compute_result(ok.operand_a, ok.operator, ok.operand_b)) == "0"
    assert format_decimal_fixed(compute_result(Decimal("0"), "*", Decimal("-5"))) == "0"

def test_more_than_10_decimal_places_rejected() -> None:
    with pytest.raises(ValidationError):
        CalculateApiRequest(operand_a="0.12345678901", operator="+", operand_b="1")

def test_xxe_payload_rejected_safely() -> None:
    malicious = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///nonexistent-xxe-probe">]>'
        b'<Envelope>&xxe;</Envelope>'
    )
    with pytest.raises(SoapEnvelopeError):
        parse_submit_request_xml(malicious)
```
Ergänze Tests für SOAP-Request/Response-Roundtrip, Fault-Parsing, WSDL-Wohlgeformtheit, `current_traceparent()` / `span_link_from_traceparent()` und `AsyncTcpRelay` (lokaler Echo-Loopback-Test).

- [ ] **Step 2: Führe Pytest im Worktree `worktrees/task-02-shared-core` aus und verifiziere FAIL**

Run: `TMPDIR="$PWD/tmp" .venv/bin/pytest tests/unit -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'services.shared'`).

- [ ] **Step 3: Implementiere `models.py`, `decimal_math.py`, `soap_protocol.py` und `otel.py`**

Implementiere exakt die unter `Produces` definierten Signaturen mit Pflicht-Header, Google-Docstrings und strikter Typisierung.

- [ ] **Step 4: Führe Unit-Tests, `ruff` und `pyright` aus**

Run: `TMPDIR="$PWD/tmp" .venv/bin/ruff check services tests && TMPDIR="$PWD/tmp" .venv/bin/ruff format --check services tests && TMPDIR="$PWD/tmp" .venv/bin/pyright && TMPDIR="$PWD/tmp" .venv/bin/pytest tests/unit -v`
Expected: PASS (alle Checks grün, 0 Fehler).

- [ ] **Step 5: Committe auf `feature/TASK-02-shared-core` und merge nach Review in `main`**

```bash
git add services tests
git commit -m "feat(shared): add decimal validation, XXE-safe SOAP 1.1 protocol, and OTel helpers"
```

---

### Task 3: Backend-Service — SOAP-1.1/WSDL-Server, Async-Worker (DB vor MQ) & PostgreSQL-Init (`services/backend/`, `services/db/`)

*(Kann nach Abschluss von Task 2 parallel zu Task 4 und Task 5 in eigenem Worktree `worktrees/task-03-backend-soap` durch `@fixer` ausgeführt werden.)*

**Files:**
- Create: `services/backend/__init__.py`, `services/backend/config.py`, `services/backend/repository.py`, `services/backend/mq_publisher.py`, `services/backend/worker.py`, `services/backend/app.py`, `services/backend/Containerfile`
- Create: `services/db/01-init.sh`
- Test: `tests/unit/test_backend_soap.py`

**Interfaces:**
- Consumes: `services.shared.models`, `services.shared.decimal_math`, `services.shared.soap_protocol`, `services.shared.otel`.
- Produces:
  - `services.backend.repository.CalculationRepository`: `async def insert_calculation(cmd: SubmitCalculationCommand, result: Decimal) -> datetime` (`INSERT INTO calculations ... RETURNING created_at`).
  - `services.backend.mq_publisher.ResultStreamPublisher`:
    - `async def publish_success(record: CalculationRecord, traceparent: str) -> None` (`XADD calc:result:<calculation_id> MAXLEN 1 * status ok ...` + `EXPIRE 60`).
    - `async def publish_error(calculation_id: UUID, detail: str, traceparent: str) -> None` (`XADD calc:result:<calculation_id> MAXLEN 1 * status error error_code INTERNAL_ERROR detail ...` + `EXPIRE 60`).
  - `services.backend.app.create_backend_app(...) -> FastAPI`:
    - `GET /healthz` liefert `200 {"status": "ok"}`
    - `GET /ws/calculator.wsdl` liefert `200` (`text/xml`)
    - `POST /ws/calculator` liefert `202` (`text/xml`, SOAP `SubmitCalculationResponse`) bei gültigem SOAP-Request; `400` (`text/xml`, SOAP-Fault) bei `SoapEnvelopeError` oder Validierungsfehler (`/ 0`, XXE, ungültige Zahl).
  - `services/db/01-init.sh`: Erstellt Tabelle `calculations`, Index `idx_calculations_created_at_desc` und Rolle `otel_monitor` (`GRANT pg_monitor TO otel_monitor;`).

- [ ] **Step 1: Schreibe die fehlschlagenden Backend-Tests (`tests/unit/test_backend_soap.py`)**

Teste mit ASGI-`httpx.AsyncClient` und Fake-Repository / Fake-Publisher:
1. `GET /ws/calculator.wsdl` liefert gültiges WSDL-XML mit `SubmitCalculation`.
2. `POST /ws/calculator` mit gültigem SOAP-Request liefert `202 Accepted` und führt **zuerst** `insert_calculation` und **erst danach** `publish_success` mit identischem ISO-Timestamp aus.
3. `POST /ws/calculator` mit `operator="/"` und `operand_b="0"` liefert `400` SOAP-Fault und ruft weder DB noch MQ auf.
4. `test_db_failure_after_202_publishes_error_stream`: Wirft `insert_calculation` eine Exception, wird `publish_error` mit `status="error"` aufgerufen und keine unbehandelte Task-Exception geloggt.

- [ ] **Step 2: Führe Pytest aus und verifiziere FAIL**

Run: `TMPDIR="$PWD/tmp" .venv/bin/pytest tests/unit/test_backend_soap.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'services.backend'`).

- [ ] **Step 3: Implementiere Backend-Module, `services/db/01-init.sh` und `services/backend/Containerfile`**

- `worker.py` hält laufende Tasks in `set[asyncio.Task[None]]` mit `discard`-Callback und überträgt `otel_context.get_current()` explizit in den Worker-Task.
- `Containerfile` basiert auf `docker.io/library/python:3.12-slim`, setzt `PYTHONDONTWRITEBYTECODE=1`, legt Non-Root-User `uid 10001` an und startet `uvicorn services.backend.app:create_backend_app --factory --host 0.0.0.0 --port 8001`.

- [ ] **Step 4: Führe Tests, `ruff`, `pyright` und `shellcheck` aus**

Run: `TMPDIR="$PWD/tmp" shellcheck services/db/01-init.sh && TMPDIR="$PWD/tmp" .venv/bin/ruff check services/backend tests/unit/test_backend_soap.py && TMPDIR="$PWD/tmp" .venv/bin/pyright && TMPDIR="$PWD/tmp" .venv/bin/pytest tests/unit/test_backend_soap.py -v`
Expected: PASS.

- [ ] **Step 5: Committe auf `feature/TASK-03-backend-soap`**

```bash
git add services/backend services/db tests/unit/test_backend_soap.py
git commit -m "feat(backend): implement SOAP 1.1 service, DB-first async worker, and init schema"
```

---

### Task 4: Frontend-Service — REST-API, Async-SOAP-Client, Redis-`XREAD`, DB-Historie & OTel-Gateway (`services/frontend/`)

*(Kann parallel zu Task 3 und Task 5 in eigenem Worktree `worktrees/task-04-frontend-gateway` durch `@fixer` ausgeführt werden.)*

**Files:**
- Create: `services/frontend/__init__.py`, `services/frontend/config.py`, `services/frontend/soap_client.py`, `services/frontend/mq_reader.py`, `services/frontend/recent_records.py`, `services/frontend/otel_gateway.py`, `services/frontend/app.py`, `services/frontend/Containerfile`
- Test: `tests/unit/test_frontend_api.py`

**Interfaces:**
- Consumes: `services.shared.models`, `services.shared.decimal_math`, `services.shared.soap_protocol`, `services.shared.otel`.
- Produces:
  - `services.frontend.soap_client.BackendSoapClient`: `async def submit_calculation(cmd: SubmitCalculationCommand) -> None` (sendet SOAP-1.1-Envelope via `httpx.AsyncClient` mit `connect=1.0s, read=2.0s` an `POST /ws/calculator`; erwartet `202`; wandelt `SoapClientFaultError` in Domain-Validierungsfehler für `HTTP 422`, Verbindungsfehler für `HTTP 502`).
  - `services.frontend.mq_reader.ResultStreamReader`: `async def await_result(calculation_id: UUID, timeout_ms: int = 5000) -> CalculationRecord` (`XREAD COUNT 1 BLOCK <timeout_ms> STREAMS calc:result:<calculation_id> 0-0`; knüpft Span-Link über `span_link_from_traceparent`; hebt `BackendComputationError` (`502`) bei `status == "error"` und `ResultTimeoutError` (`504`) bei leerem Ablauf).
  - `services.frontend.recent_records.RecentCalculationsReader`: Methode `fetch_latest_ten()` liefert `list[CalculationRecord]` aus PostgreSQL (`ORDER BY created_at DESC, id DESC LIMIT 10`).
  - `services.frontend.app.create_frontend_app(...) -> FastAPI`:
    - `GET /healthz` liefert `200 {"status": "ok"}`
    - `POST /api/calculate` liefert `200 CalculationRecord` | `422` | `502` | `504`
    - Endpunkt für die Historie (`/api/history` per HTTP `GET`) liefert `200 {"items": [...]}` (max. 10 Einträge)
    - `POST /otel/v1/traces` leitet max. 262 144 Bytes OTLP-Payload an `http://otel-collector:4318/v1/traces` weiter (`413` bei Übergröße).
    - `GET /api/health` prüft DB, Redis sowie Collector (`http://otel-collector:13133/` + Span-Zähler aus `http://otel-collector:8888/metrics`) und liefert `{"status": "ok", "db": "ok", "mq": "ok", "collector_healthy": bool, "accepted_spans": int, "failed_spans": int}`.
    - Startet im Lifespan `AsyncTcpRelay` (`0.0.0.0:4317` zu `otel-collector:4317`), sofern aktiviert.

- [ ] **Step 1: Schreibe die fehlschlagenden Frontend-Tests (`tests/unit/test_frontend_api.py`)**

Teste:
1. `POST /api/calculate` vergibt `calculation_id`, ruft `BackendSoapClient.submit_calculation` auf, liest das Ergebnis aus `ResultStreamReader.await_result` und gibt `200` zurück.
2. `POST /api/calculate` mit `/` und `0` liefert sofort `422` ohne SOAP-Aufruf; ein SOAP-Fault vom Backend wird ebenfalls auf `422` abgebildet.
3. `status == "error"` im Stream liefert `502`; Timeout liefert `504`.
4. Der Historien-Endpunkt liefert maximal 10 Einträge in absteigender Reihenfolge.
5. `test_otel_proxy_rejects_oversized_payload`: `POST /otel/v1/traces` über 256 KiB liefert `413`; gültiges OTLP-Payload wird weitergereicht.

- [ ] **Step 2: Führe Pytest aus und verifiziere FAIL**

Run: `TMPDIR="$PWD/tmp" .venv/bin/pytest tests/unit/test_frontend_api.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'services.frontend'`).

- [ ] **Step 3: Implementiere Frontend-Module und `services/frontend/Containerfile`**

Non-Root `uid 10001`, `PYTHONDONTWRITEBYTECODE=1`, Redis-Pool `max_connections=32`, exponiert intern `:8000` und `:4317` und startet `uvicorn services.frontend.app:create_frontend_app --factory --host 0.0.0.0 --port 8000`.

- [ ] **Step 4: Führe Tests, `ruff` und `pyright` aus**

Run: `TMPDIR="$PWD/tmp" .venv/bin/ruff check services/frontend tests/unit/test_frontend_api.py && TMPDIR="$PWD/tmp" .venv/bin/pyright && TMPDIR="$PWD/tmp" .venv/bin/pytest tests/unit/test_frontend_api.py -v`
Expected: PASS.

- [ ] **Step 5: Committe auf `feature/TASK-04-frontend-gateway`**

```bash
git add services/frontend tests/unit/test_frontend_api.py
git commit -m "feat(frontend): add REST API, async SOAP client, Redis stream reader, and OTel gateway"
```

---

### Task 5: WebUI — Horizontal geteilte Oberfläche, Browser-OTel-Tracing & Gehärtetes Nginx (`services/webui/`)

*(Kann parallel zu Task 3 und Task 4 in eigenem Worktree `worktrees/task-05-webui` durch `@designer` ausgeführt werden.)*

**Files:**
- Create: `services/webui/static/index.html`, `services/webui/static/styles.css`, `services/webui/static/app.js`, `services/webui/static/otel-browser.js`
- Create: `services/webui/nginx.conf`, `services/webui/Containerfile`
- Test: `tests/unit/test_webui_assets.py`

**Interfaces:**
- Consumes: Öffentliche Endpunkte auf gleichem Origin: `POST /api/calculate`, Historien-Abruf per `GET`, `POST /otel/v1/traces`.
- Produces:
  - Stabile DOM-Selektoren für E2E-Tests in `index.html`:
    - `#top-calculator-pane` (oberer Bereich) und `#bottom-records-pane` (unterer Bereich für die letzten 10 Ergebnisse, visuell & strukturell horizontal getrennt; im Viewport liegt `#bottom-records-pane` unterhalb von `#top-calculator-pane`).
    - `#operand-a`, `#operator` (`+`, `-`, `*`, `/`), `#operand-b`, `#calculate-btn`, `#current-result`, `#error-banner`, `#records-body`, `#records-empty`.
  - `otel-browser.js`: Erzeugt pro Klick/Ladevorgang W3C `traceparent` (`00-<32hex>-<16hex>-01`), übergibt ihn im `fetch`-Header und sendet den Browser-Span (`service.name = "calculator-webui-browser"`) als OTLP/HTTP-JSON an `POST /otel/v1/traces`.
  - `nginx.conf` & `Containerfile` auf `docker.io/nginxinc/nginx-unprivileged:1.27.5-alpine-otel`:
    - `load_module modules/ngx_http_otel_module.so;` (Pfad im Image beim Build geprüft), `pid /tmp/nginx.pid;`, `server_tokens off;`.
    - `otel_exporter { endpoint frontend:4317; }`, `otel_service_name calculator-webui-nginx;`, `otel_trace on;`, `otel_trace_context propagate;`.
    - `location /api/` leitet an `http://frontend:8000/api/` weiter; `location = /otel/v1/traces` mit `limit_except POST { deny all; }`, `client_max_body_size 256k;`, `limit_req` leitet an `http://frontend:8000/otel/v1/traces` weiter.

- [ ] **Step 1: Schreibe den fehlschlagenden Asset- & Konfigurations-Test (`tests/unit/test_webui_assets.py`)**

Prüft Vorhandensein aller Pflicht-IDs (`#top-calculator-pane`, `#bottom-records-pane`, `#operand-a`, `#operator`, `#operand-b`, `#calculate-btn`, `#current-result`, `#error-banner`, `#records-body`), OTel-Header-/Endpoint-Nutzung in `otel-browser.js` sowie die Sicherheitsdirektiven (`server_tokens off`, `client_max_body_size 256k`, `limit_except POST`, `otel_trace_context propagate`, `1.27.5-alpine-otel`) in `nginx.conf`/`Containerfile`.

- [ ] **Step 2: Führe Pytest aus und verifiziere FAIL**

Run: `TMPDIR="$PWD/tmp" .venv/bin/pytest tests/unit/test_webui_assets.py -v`
Expected: FAIL (Dateien fehlen).

- [ ] **Step 3: Gestalte und implementiere WebUI, Browser-OTel-Modul, `nginx.conf` und `Containerfile`**

Klare, hochwertige visuelle Hierarchie mit deutlicher horizontaler Zweiteilung (Rechner oben, letzte 10 Berechnungen mit Timestamp unten), sofortiger Inline-Validierung bei `/` + `0`, Tastaturbedienbarkeit und Ladezustand.

- [ ] **Step 4: Verifiziere Unit-Tests und baue testweise das `webui`-Image (prüft Nginx-OTel-Modulpfad & Config-Syntax via `nginx -t`)**

Run: `TMPDIR="$PWD/tmp" .venv/bin/pytest tests/unit/test_webui_assets.py -v && podman build --tag calc-webui-syntaxcheck services/webui && podman run --rm calc-webui-syntaxcheck nginx -t`
Expected: PASS (`nginx: configuration file ... test is successful`).

- [ ] **Step 5: Committe auf `feature/TASK-05-webui`**

```bash
git add services/webui tests/unit/test_webui_assets.py
git commit -m "feat(webui): build horizontally split calculator UI, browser OTel tracer, and hardened nginx"
```

---

### Task 6: Integrations-Suite, `podman-compose`-Stack (`edge_net`/`core_net` + `otel-collector` + `oteltui`) & Playwright-E2E

**Files:**
- Create: `services/otel/otel-collector-config.yaml`
- Create: `podman-compose.yml`
- Create: `scripts/stack-up.sh`, `scripts/stack-down.sh`, `scripts/run-e2e.sh`
- Create: `tests/integration/test_distributed_flow_and_otel.py`
- Create: `tests/e2e/test_stack_playwright.py`
- Modify: `README.md`, `CHANGELOG.md`, `docs/observability.md` (finale Bedienungs- & `podman attach calc-oteltui`-Hinweise)

**Interfaces:**
- Consumes: Integrierte Tasks 1–5 auf `main`.
- Produces:
  - Vollständiger 7-Container-Stack in `podman-compose.yml` (`webui`, `frontend`, `backend`, `db`, `mq`, `otel-collector`, `oteltui`), `edge_net` = `{webui, frontend}`, `core_net` = `{frontend, backend, db, mq, otel-collector, oteltui}`, einziger Host-Port `${LOOPBACK_BIND}:${WEBUI_PORT:-8080}:8080`.
  - Grüne Integrations-Suite (`tests/integration/`) und grüne Playwright-E2E-Suite (`tests/e2e/`) über `scripts/run-e2e.sh`.

- [ ] **Step 1: Schreibe den fehlschlagenden Integrations-Test (`tests/integration/test_distributed_flow_and_otel.py`) und den Playwright-E2E-Test (`tests/e2e/test_stack_playwright.py`)**

- Integrationstest koppelt die echte `create_frontend_app` per ASGI-Transport mit der echten `create_backend_app` (über den echten SOAP-1.1-HTTP-Pfad!), In-Memory-DB/Stream-Fakes + echtem OpenTelemetry `InMemorySpanExporter` und prüft:
  1. WSDL-Abruf, `+`, `-`, `*`, `/` Ende-zu-Ende, `0.1 + 0.2 == "0.3"`.
  2. `/ 0` (inkl. `-0.0`) wird abgelehnt und taucht nicht in den gespeicherten Einträgen auf.
  3. Nach 12 Berechnungen liefert der Historien-Abruf exakt die neuesten 10 Einträge.
  4. Zusammenhängende `trace_id` über Frontend-Span, SOAP-Request-Span, Backend-Span, `calculator.compute` und Span-Link im `mq.await_result`-Span.
- Playwright-E2E-Test (startet `/usr/bin/chromium-browser` headless mit `--user-data-dir=<git-root>/tmp/chromium-e2e`) prüft gegen `http://localhost:8080`:
  1. `/api/health` meldet `status == "ok"` und `collector_healthy == True`.
  2. Geometrie-Check: `bounding_box("#bottom-records-pane")["y"] >= bounding_box("#top-calculator-pane")["y"] + bounding_box("#top-calculator-pane")["height"]` (echte horizontale Trennung oben/unten!).
  3. Führt 12 Berechnungen über die UI aus (alle 4 Operatoren), prüft aktuelles Ergebnis oben und exakt 10 Historieneinträge mit Timestamp unten.
  4. Prüft Division durch `0` in der UI: Fehlermeldung sichtbar, Historie unverändert.
  5. Prüft `/api/health`: `accepted_spans` positiv und `failed_spans == 0` (Telemetrie erfolgreich durch `otel-collector` an `oteltui` exportiert).

- [ ] **Step 2: Verifiziere, dass die neuen Tests vor der Stack-Konfiguration fehlschlagen**

Run: `TMPDIR="$PWD/tmp" .venv/bin/pytest tests/integration -v`
Expected: FAIL.

- [ ] **Step 3: Implementiere `services/otel/otel-collector-config.yaml`, `podman-compose.yml` sowie `scripts/stack-up.sh`, `scripts/stack-down.sh` und `scripts/run-e2e.sh`**

- `scripts/stack-up.sh` prüft `config/local-secrets.conf` fail-fast (und bietet ein explizites `--init-local-secrets`-Flag, das zufällige 32-Zeichen-Passwörter rein lokal in `config/local-secrets.conf` mit `chmod 600` anlegt) und wartet mit hartem Timeout (90 s) auf `/api/health`.
- `yamllint` prüft `podman-compose.yml` und `services/otel/otel-collector-config.yaml`.

- [ ] **Step 4: Führe Linter, Unit-Tests, Integrations-Tests und den kompletten Podman-Playwright-E2E-Lauf aus**

Run:
```bash
TMPDIR="$PWD/tmp" .venv/bin/ruff check .
TMPDIR="$PWD/tmp" .venv/bin/ruff format --check .
TMPDIR="$PWD/tmp" .venv/bin/pyright
TMPDIR="$PWD/tmp" yamllint podman-compose.yml services/otel/otel-collector-config.yaml
TMPDIR="$PWD/tmp" shellcheck scripts/*.sh services/db/01-init.sh
TMPDIR="$PWD/tmp" .venv/bin/pytest tests/unit tests/integration -v
TMPDIR="$PWD/tmp" scripts/run-e2e.sh
```
Expected: PASS auf allen Ebenen; `podman ps` zeigt alle 7 Container des Stacks gesund, einzig exponierter Port ist Loopback `:8080`, `podman attach calc-oteltui` zeigt die eingegangenen Traces & Metriken.

- [ ] **Step 5: Aktualisiere `CHANGELOG.md`, `docs/session-log.md`, Backlog-Status und committe auf `feature/TASK-06-integration-compose-e2e`**

```bash
git add .
git commit -m "feat(stack): wire podman-compose isolation, otel-collector, otel-tui, and playwright e2e suite"
```
