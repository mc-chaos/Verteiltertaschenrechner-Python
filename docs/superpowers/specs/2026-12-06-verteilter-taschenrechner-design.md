# Design-Spezifikation: Verteilter Taschenrechner (Python)

- **Datum:** 2026-12-06
- **Status:** Historisch; aktuelle Architektur in [`architecture.md`](../../architecture.md), [ADR-006](../../adr/ADR-006-berechnungs-microservices.md) und [ADR-012](../../adr/ADR-012-collector-edge-net-and-otlp-tls.md). Ursprünglich freigegeben (inkl. Update 5.1 Zero-Collector-Expose & Update 5.4 SOAP Frontend→Backend, rein lokaler Git-Workflow)
- **Projektpfad:** `<git-root>`

---

## 1. Zielsetzung & Hintergrund (Intent & Why)

Dieses Projekt dient als praxisnahes Referenz- und Testprojekt für **`oh-my-opencode-slim`** (Multi-Agent-Orchestrierung mit `@oracle`, `@designer`, `@fixer`, `@explorer`, isolierte Git-Worktrees unter `<git-root>/worktrees/`, Spec-Driven Development & TDD).

Fachlich wird ein **verteilter Taschenrechner** für anonyme Nutzer umgesetzt, dessen Komponenten auf getrennte Container aufgeteilt sind (`webui`, `frontend`, `backend`, `db`, `mq`), ergänzt um durchgängige **OpenTelemetry-Instrumentierung** aller Schichten mit Visualisierung in **`otel-tui`**.

---

## 2. Ziele, Nicht-Ziele & Anti-Ziele

### Ziele
1. **Strikte Selbstgeschlossenheit im Projektverzeichnis:**
   - Sämtliche Dateien, Caches, temporären Verzeichnisse (`<git-root>/tmp/`), virtuellen Umgebungen (`<git-root>/.venv/`), Browser-Profile und Git-Worktrees (`<git-root>/worktrees/`) liegen **ausschließlich innerhalb dieses Projektverzeichnisses**. Kein Zugriff auf externes System-Temp oder Verzeichnisse außerhalb des Projektbaums.
2. **Saubere 5-Komponenten-Anwendungsarchitektur** (`webui`, `frontend`, `backend`, `db`, `mq`) plus Observability-Stack (`otel-collector`, `oteltui`), jeweils im eigenen Container und startbar über **`podman-compose`**.
3. **Minimale Angriffsfläche (Single-Port-Expose):**
   - Einzig `webui` exponiert einen Loopback-Port zum Host (`:8080`). Im `edge_net` befinden sich **nur `webui` und `frontend`** — auch `otel-collector` liegt ausschließlich im internen `core_net`. API-Aufrufe (`/api/**`) und Telemetrie (`/otel/**`) werden kontrolliert über `webui` → `frontend` nach innen weitergereicht.
4. **Zweigeteilte WebUI (horizontal getrennt):**
   - **Oberer Bereich:** Eingabe von zwei Operanden + Auswahl einer Grundrechenart (`+`, `-`, `*`, `/`), Absenden und Anzeige des aktuellen Ergebnisses bzw. klarer Validierungs-/Fehlermeldungen.
   - **Unterer Bereich:** Anzeige der **letzten 10 Berechnungen** inklusive Zeitstempel (neueste zuerst).
5. **Asynchroner Berechnungsfluss über SOAP + MQ + DB:**
   - `webui` sendet Eingaben per JSON/HTTP an `frontend`.
   - `frontend` vergibt eine `calculation_id` (UUIDv4) und übergibt den Auftrag **asynchron via SOAP 1.1 (HTTP `202 Accepted`)** an `backend`.
   - `backend` berechnet das Ergebnis, persistiert den Datensatz zuerst verbindlich mit UTC-Timestamp in `db` und stellt das Ergebnis danach in `mq` bereit.
   - `frontend` liest das zur `calculation_id` gehörende Ergebnis aus `mq` und gibt es an `webui` zurück; für den unteren UI-Bereich liest `frontend` die letzten 10 Einträge direkt aus `db`.
6. **Durchgängige OpenTelemetry-Instrumentierung:**
   - Sichtbarkeit aller Komponenten in **`otel-tui`** (`v0.7.6`), inklusive korreliertem End-to-End-Trace über Browser → Nginx → Frontend → SOAP → Backend → PostgreSQL & Redis Streams → Frontend sowie Server-Metriken von PostgreSQL und Redis.
7. **Governance, Dokumentation & Qualitätssicherung auf Produktionsniveau (rein lokal):**
   - Rein lokaler Git-Workflow ohne GitHub-Remote: Haupt-Checkout bleibt auf `main`; Feature-Branches laufen in `<git-root>/worktrees/<slug>/` und werden nach grünen Checks und Review lokal (`--no-ff`) nach `main` gemerged.
   - Projekt-Governance mit `AGENTS.md`, `README.md`, `CHANGELOG.md` (Keep a Changelog), modularer Anker-Kette (`README.md` → `docs/index.md` → `docs/PROJECT.md` + Themen-Shards), Autohook-Git-Hooks (`.githooks/`), `scripts/doctor.sh` und Aufgabenverwaltung über `backlog` (`backlog/tasks/`).
   - Lokales **`.venv` mit Python 3.12** (`uv`), Linter/Formatter/Typprüfung sowie Unit-, Integrations- und Browser-E2E-Tests.

### Nicht-Ziele
- Authentifizierung, Benutzerkonten oder mandantenfähige Historien (anonyme Nutzung, globale Historie).
- Freitext-Formelparser mit Klammern/Operator-Präzedenzketten (genau zwei Operanden und ein Operator aus `+`, `-`, `*`, `/`).
- GitHub-Remote / externe CI-Runner oder Cloud-/Kubernetes-Deployment.

### Anti-Ziele (Ausschlusskriterien)
- **Keine Dateien oder Temp-Artefakte außerhalb von `<git-root>/`** (alle Skripte/Tests setzen `TMPDIR="<git-root>/tmp"` und lokale Cache-Pfade).
- **Keine Secrets oder rohen IP-Adressen im Repository oder in Dokumentation:** Passwörter stehen ausschließlich in der git-ignorierten Datei `config/local-secrets.conf`; versioniert wird nur `config/env-template` mit Platzhaltern (`<POSTGRES_PASSWORD>`, `<REDIS_PASSWORD>`, `<OTEL_MONITOR_PASSWORD>`, `<LOOPBACK_BIND>`).
- **Keine LLM-spezifischen lokalen Konfigurationsordner im Git:** `.claude/`, `.opencode/`, `.cursor/` stehen von Beginn an in `.gitignore`; projektportable Agent-Skills liegen ausschließlich unter `.agents/`.
- **Keine ungepinnten `:latest`-Container-Tags**, kein zweiter exponierter Host-Port neben `webui`, kein `sudo`-Bedarf.
- **Keine Umgehung des Datenflusses:** Das Backend liefert im SOAP-Call ausschließlich `202 Accepted` (bzw. `<soap:Fault>` bei ungültiger Eingabe); das Rechenergebnis fließt zwingend über `mq` ans `frontend`.

---

## 3. Rahmenbedingungen (Constraints)

- **Host-Umgebung:** Linux (Fedora, SELinux **Enforcing**), Rootless Podman `6.2.1` (`netavark`), `podman-compose 1.6.0`, `uv 0.13.10`, `backlog`-CLI, `/usr/bin/chromium-browser`.
- **SELinux-Kompatibilität:** Alle Bind-Mounts in `podman-compose.yml` tragen zwingend das `:Z`-Label; kein Host-Pfad wird gleichzeitig mit `:Z` in zwei verschiedene Container gemountet (`webui` baut seine Config und statischen Assets direkt ins eigene Container-Image ein).
- **Python-Version & Abhängigkeiten:** Host-System-Python ist `3.15.2`; sowohl `.venv` (`uv venv --python 3.12 .venv` + `uv.lock`) als auch die Python-Container nutzen **Python 3.12** (`python:3.12-slim`). XML-Parsing für SOAP nutzt zwingend **`defusedxml`** gegen XXE-/Entity-Expansion-Angriffe.
- **Eingaberegel für `0` (vom Anwender festgelegt):**
  - `0` ist **als zweiter Wert (`operand_b`) bei Division (`operator == "/"`) kein akzeptierter Eingabewert** und wird bereits in `webui` sowie in `frontend` (`HTTP 422`) und `backend` (`<soap:Fault>` Client-Fehler) abgewiesen.
  - In allen anderen Kombinationen (`5 + 0`, `0 * 7`, `0 / 5`, `5 - 0`) ist `0` erlaubt.
  - Abgewiesene Eingaben erzeugen **keinen** Eintrag in `db`.
- **Zahlenbereich & Dezimal-Vertrag (exakte Übereinstimmung API ↔ DB):**
  - Operanden müssen endliche Dezimalzahlen im Bereich `[-1e12, 1e12]` mit **maximal 10 Nachkommastellen** sein (`NaN`, `Inf`, `>10` Nachkommastellen oder Bereichsüberschreitung → Ablehnung).
  - Berechnungen erfolgen mit Python `Decimal` (aus String konvertiert, z. B. `0.1 + 0.2 == 0.3`).
  - Ergebnisse (auch bei `*` und `/`) werden mit `ROUND_HALF_UP` auf maximal 10 Nachkommastellen quantisiert und als Festkomma-String ohne nachgestellte Nachkomma-Nullen und **ohne wissenschaftliche Notation** formatiert (z. B. `"100"`, `"0.3"`, `"-12.5"`). Dadurch liefern `POST /api/calculate` und `GET /api/history` für jede `calculation_id` bitidentische Werte.

---

## 4. Betrachtete Ansätze & Architekturentscheidung

1. **Ansatz 1 — Nginx + FastAPI/SOAP + PostgreSQL + RabbitMQ:** Klassischer AMQP-Broker, höherer Ressourcenverbrauch und längere Startzeit.
2. **Ansatz 2 (Gewählt) — Nginx + FastAPI (REST außen / SOAP innen) + PostgreSQL + Redis Streams (`redis:7.4.1-alpine`):** Startet in ~1 s, minimaler Speicherbedarf, unterstützt blockierendes Lesen (`XREAD BLOCK`) ab Stream-Beginn (`0-0`) ohne Subscribe-Race-Conditions.
3. **Ansatz 3 — Nginx + FastAPI/SOAP + PostgreSQL + NATS Core:** Ohne JetStream keine Pufferung zwischen Publish und Subscribe.

**Observability- & Isolations-Entscheidung:** Weder `frontend` noch `otel-collector` werden auf dem Host oder direkt neben `webui` exponiert: `edge_net` enthält ausschließlich `webui` und `frontend`. `frontend` fungiert als kontrolliertes internes Gateway ins `core_net` (reicht `/otel/v1/traces` per HTTP sowie Nginx-OTel-gRPC über einen lokalen Relay-Port `:4317` an `otel-collector` weiter).

---

## 5. Komponenten, Sicherheit & Schnittstellen

### 5.1 Container-Topologie, strikte Netzwerksegmentierung & Härtung

Zwei strikt getrennte Podman-Netzwerke:
- **`edge_net`:** **nur** `webui` und `frontend` (`webui` erreicht weder `db`, `mq`, `backend` noch `otel-collector` direkt).
- **`core_net`:** `frontend`, `backend`, `db`, `mq`, `otel-collector`, `oteltui`.

| Service | Image (verifiziert & gepinnt) | Host-Bindung | Netze | Härtung & Healthcheck |
|---|---|---|---|---|
| `webui` | Eigener Build auf `docker.io/nginxinc/nginx-unprivileged:1.27.5-alpine-otel` | `<LOOPBACK_BIND>:${WEBUI_PORT:-8080}:8080` *(einziger Host-Port!)* | `edge_net` | `User=101`, `read_only: true`, `tmpfs: /tmp`, `cap_drop: [ALL]`, `no-new-privileges` |
| `frontend` | Eigener Build auf `docker.io/library/python:3.12-slim` | keine (intern `:8000` HTTP + `:4317` OTel-gRPC-Relay) | `edge_net`, `core_net` | `uid=10001`, `read_only: true`, `tmpfs: /tmp`, `cap_drop: [ALL]`, `no-new-privileges`; HC via `python urllib` auf `/healthz` |
| `backend` | Eigener Build auf `docker.io/library/python:3.12-slim` | keine (intern `:8001` SOAP/WSDL) | `core_net` | `uid=10001`, `read_only: true`, `tmpfs: /tmp`, `cap_drop: [ALL]`, `no-new-privileges`; HC via `python urllib` auf `/healthz` |
| `db` | `docker.io/library/postgres:16.6-alpine` | keine (intern `:5432`) | `core_net` | Named Volume `calc_pgdata`, `init-db:ro,Z`, `no-new-privileges`; HC via `pg_isready` |
| `mq` | `docker.io/library/redis:7.4.1-alpine` | keine (intern `:6379`) | `core_net` | `--requirepass "$$REDIS_PASSWORD" --save "" --appendonly no`, `no-new-privileges`; HC via `REDISCLI_AUTH=$$REDIS_PASSWORD redis-cli ping` |
| `otel-collector` | `docker.io/otel/opentelemetry-collector-contrib:0.114.0` | keine (intern `:4317`, `:4318`, `:13133`, `:8888`) | `core_net` | `uid=10001`, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`, `otel-collector-config.yaml:ro,Z`, `env_file` |
| `oteltui` | `docker.io/ymtdzzz/otel-tui:v0.7.6` | keine (intern `:4317`, `tty: true`, `stdin_open: true`, `container_name: calc-oteltui`) | `core_net` | `User=nonroot`, `read_only: true`, `tmpfs: /tmp`, `cap_drop: [ALL]`, `no-new-privileges` |

### 5.2 Datenmodell (`db` — PostgreSQL)

`services/db/` legt das Anwendungsschema sowie eine dedizierte Least-Privilege-Monitoring-Rolle `otel_monitor` (`GRANT pg_monitor TO otel_monitor;`) für den `otel-collector` an:

```sql
CREATE TABLE IF NOT EXISTS calculations (
    id BIGSERIAL PRIMARY KEY,
    calculation_id UUID NOT NULL UNIQUE,
    operand_a NUMERIC(24, 10) NOT NULL,
    operator VARCHAR(1) NOT NULL CHECK (operator IN ('+', '-', '*', '/')),
    operand_b NUMERIC(24, 10) NOT NULL,
    result NUMERIC(36, 10) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_no_div_zero CHECK (NOT (operator = '/' AND operand_b = 0))
);

CREATE INDEX IF NOT EXISTS idx_calculations_created_at_desc
    ON calculations (created_at DESC, id DESC);
```

### 5.3 Verbindliche Schreibreihenfolge & Nachrichtenmodell (`mq` — Redis Streams)

Im `backend` läuft der Berechnungs-Worker über `asyncio.create_task` (mit gehaltener Task-Referenzmenge, Done-Callback zum Exception-Logging und explizit übertragenem OTel-Context):

1. **Berechnung** mit `Decimal` im Span `calculator.compute`.
2. **DB-Persistenz zuerst:** `INSERT INTO calculations (...) VALUES (...) RETURNING created_at` inkl. abgeschlossenem Transaktions-Commit. Das von PostgreSQL gelieferte `created_at` ist die **einzige Zeitstempel-Quelle**.
3. **MQ-Bereitstellung erst nach DB-Commit:** Garantiert, dass ein sofortiges `GET /api/history` nach Erhalt des MQ-Ergebnisses den neuen Datensatz bereits sieht.
   - Stream-Key: `calc:result:<calculation_id>` (`calculation_id` vorab strikt als UUID validiert).
   - Erfolgspayload: `XADD calc:result:<calculation_id> MAXLEN 1 * status ok calculation_id <uuid> operand_a <str> operator <op> operand_b <str> result <str> created_at <iso8601> traceparent <w3c-traceparent>` + `EXPIRE calc:result:<calculation_id> 60`.
   - Fehlerpayload (falls DB-Write nach `202` fehlschlägt): `XADD calc:result:<calculation_id> MAXLEN 1 * status error error_code INTERNAL_ERROR detail "Berechnung fehlgeschlagen" traceparent <w3c-traceparent>` + `EXPIRE 60` → `frontend` antwortet sofort mit `502 Bad Gateway`.
4. **Abholung im `frontend`:** `XREAD COUNT 1 BLOCK 5000 STREAMS calc:result:<calculation_id> 0-0` (Redis-Pool `max_connections >= 32`; SOAP-HTTP-Timeout `frontend → backend`: `connect=1.0s, read=2.0s`).

### 5.4 Schnittstellen (Außen HTTP/JSON via Proxy · Innen SOAP 1.1 mit WSDL)

#### Öffentlich über `webui` (`nginx` → `frontend:8000`)
- **`POST /api/calculate`:** Body `{"operand_a": "12.5", "operator": "*", "operand_b": "4"}` → `200 OK` mit `calculation_id`, `operand_a`, `operator`, `operand_b`, `result`, `created_at`; `422` bei ungültiger Eingabe oder `/ 0`; `502`/`504` bei Infrastrukturfehler/Timeout.
- **`GET /api/history`:** → `200 OK` `{"items": [...]}` (max. 10 neueste Einträge aus `db`, sortiert nach `created_at DESC, id DESC`).
- **`GET /api/health`:** Readiness-Prüfung (`db` + `mq` + Collector-Healthcheck via `core_net`, inkl. `accepted_spans`- und `failed_spans`-Zähler aus `http://otel-collector:8888/metrics` für E2E-Verifikation ohne offenen Collector-Port).
- **`POST /otel/v1/traces`:** Gehärteter Browser-OTLP-Weiterleitungspfad (`webui` Nginx Exact-Match, `limit_except POST`, `client_max_body_size 256k`, eigenes Rate-Limit `30r/s` mit `burst=60 nodelay` → `frontend:8000/otel/v1/traces` → `otel-collector:4318/v1/traces`).

#### Intern `frontend` → `backend` via **SOAP 1.1 (`http://backend:8001/ws/calculator`)**
- **`GET http://backend:8001/ws/calculator.wsdl`:** Liefert die formale **WSDL-1.1-Spezifikation** (`targetNamespace="urn:verteilter-taschenrechner:soap:v1"`, Service `CalculatorSoapService`, Operation `SubmitCalculation`).
- **`POST http://backend:8001/ws/calculator`:**
  - Header: `Content-Type: text/xml; charset=utf-8`, `SOAPAction: "urn:verteilter-taschenrechner:soap:v1#SubmitCalculation"`, plus W3C `traceparent` HTTP-Header (automatisch über `httpx`-OTel-Instrumentierung).
  - Request-Envelope:
    ```xml
    <?xml version="1.0" encoding="utf-8"?>
    <soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"
                      xmlns:calc="urn:verteilter-taschenrechner:soap:v1">
      <soapenv:Body>
        <calc:SubmitCalculationRequest>
          <calc:calculation_id>550e8400-e29b-41d4-a716-446655440000</calc:calculation_id>
          <calc:operand_a>12.5</calc:operand_a>
          <calc:operator>*</calc:operator>
          <calc:operand_b>4</calc:operand_b>
        </calc:SubmitCalculationRequest>
      </soapenv:Body>
    </soapenv:Envelope>
    ```
  - XML-Parsing im `backend` und `frontend` erfolgt ausschließlich über **`defusedxml.ElementTree`** (Schutz gegen XXE / Entity-Expansion).
  - Synchrone Validierung im `backend`:
    - Gültig → Startet Async-Worker (`asyncio.create_task`) und liefert **HTTP `202 Accepted`** (`text/xml`) mit `<calc:SubmitCalculationResponse><calc:calculation_id>...</calc:calculation_id><calc:status>accepted</calc:status></calc:SubmitCalculationResponse>`.
    - Ungültig (z. B. `operator == "/"` und `operand_b == 0`) → Liefert **HTTP `400 Bad Request`** (`text/xml`) mit standardkonformem **`<soapenv:Fault>`** (`<faultcode>soapenv:Client</faultcode>`, `<faultstring>...</faultstring>`), den das `frontend` sauber auf `HTTP 422` abbildet.
- **`GET /healthz` (auf `frontend:8000` und `backend:8001`):** Leichtgewichtiger Prozess-Liveness-Check für Container-Healthchecks.

### 5.5 WebUI & Nginx-Härtung

- **Horizontale Zweiteilung:** Oberes Panel für Eingabe (`operand_a`, `operator`, `operand_b`), Client-Vorab-Validierung (`operand_b == 0` bei `/` sofort gesperrt/gemeldet) und aktuelles Ergebnis; sichtbare horizontale Trennung; unteres Panel mit den letzten 10 Ergebnissen inkl. Zeitstempel.
- **Nginx-Konfiguration (`webui`):**
  - `server_tokens off;`
  - Lädt `ngx_http_otel_module.so`, aktiviert `otel_trace on; otel_trace_context propagate;` → `frontend:4317` (TCP-Relay in `frontend` leitet gRPC-Spans ins `core_net` an `otel-collector:4317` weiter).
  - Gehärtete Proxy-Locations ausschließlich zu `frontend`: `/api/` → `http://frontend:8000/api/` und `location = /otel/v1/traces` (`limit_except POST`, `256k` Limit, Rate-Limit) → `http://frontend:8000/otel/v1/traces`.

### 5.6 OpenTelemetry-Pipeline (`otel-collector` → `oteltui`)

- **Endpunkte im Collector (nur `core_net`):** OTLP Receiver auf `4317` (gRPC) und `4318` (HTTP); `health_check` auf `13133`; interne Prometheus-Metriken auf `8888`.
- **Prozessoren:** `memory_limiter` + `batch`.
- **Infrastruktur-Receiver:** `postgresql` (`tls.insecure: true`, Rolle `otel_monitor`) und `redis` (Passwort via `${env:REDIS_PASSWORD}`).
- **Exporter:** `otlp` (`endpoint: oteltui:4317`, `tls.insecure: true`) für Traces, Metriken und Logs.
- **Sichtbare Services in `otel-tui`:** `calculator-webui-browser`, `calculator-webui-nginx`, `calculator-frontend` (inkl. SOAP-Client-Span), `calculator-backend` (inkl. SOAP-Server-Span & `calculator.compute`), verknüpft in einem durchgehenden Trace via HTTP-`traceparent` + Span-Link über Redis Stream, plus PostgreSQL- und Redis-Metriken.

---

## 6. Projektstruktur, Governance & Qualitätssicherung

### Verzeichnisstruktur (alles innerhalb `<git-root>/`)

```text
Verteilter-Taschenrechner-Python/
├── .agents/                    # Projektportable Agent-Skills (falls benötigt)
├── .editorconfig
├── .githooks/                  # Autohook + Hooks (010-prevent-main-push, pre-commit, commit-msg)
├── .gitignore                  # Ignoriert: .venv/, worktrees/, tmp/, config/local-secrets.conf, .claude/, .opencode/
├── AGENTS.md                   # Verbindliche Projektregeln (knapp, verlinkt auf docs/)
├── CHANGELOG.md                # Keep a Changelog
├── README.md                   # Einstieg (Zweck, Setup, Nutzung, Architektur) → docs/index.md
├── podman-compose.yml
├── pyproject.toml              # Projektmetadaten (SemVer), ruff, pyright, pytest-Konfiguration
├── uv.lock
├── backlog/                    # Aufgabenverwaltung via backlog-CLI (backlog/tasks/)
├── config/
│   └── env-template            # Platzhalter-Vorlage für config/local-secrets.conf
├── docs/
│   ├── index.md                # Dokumentations-Index (Anker-Kette)
│   ├── PROJECT.md              # Projektübersicht & Ziele
│   ├── principles.md           # Entwicklungsprinzipien (KISS, DRY, SOLID, TDD)
│   ├── workflow.md             # Branches, worktrees/, lokaler Merge-Gate, Commits, SemVer
│   ├── quality.md              # Linter, Hooks, Testpyramide
│   ├── security.md             # Sicherheitsregeln, Container-Härtung, Secrets, XXE-Schutz
│   ├── task-management.md      # Nutzung der backlog-CLI
│   ├── architecture.md         # Komponenten-, SOAP- & Datenfluss-Details
│   ├── observability.md        # OpenTelemetry-Setup & Nutzung von otel-tui
│   ├── adr/                    # Architecture Decision Records (ADR-001 ff. + index.md)
│   ├── Agent_Memory/wiki/      # Persistentes Projektgedächtnis (index.md, log.md)
│   ├── session-log.md          # Sitzungs-Protokoll (S-001 ff.)
│   └── superpowers/
│       ├── specs/              # Diese Design-Spezifikation
│       └── plans/              # Feingranularer TDD-Implementierungsplan
├── scripts/
│   ├── doctor.sh               # Prüft Umgebung, Hooks, .venv, Podman, Backlog, Secrets
│   ├── stack-up.sh             # Fail-fast Secret-Check + podman-compose up mit Timeout
│   ├── stack-down.sh           # Sauberer Abbau
│   └── run-e2e.sh              # End-to-End-Testlauf mit lokalem TMPDIR=<git-root>/tmp
├── services/
│   ├── shared/                 # Gemeinsame Pydantic-/Decimal-Modelle, SOAP-XML-Helfer & OTel-Setup
│   ├── backend/                # FastAPI SOAP/WSDL Backend + Containerfile
│   ├── frontend/               # FastAPI REST/OTel-Gateway + Async SOAP-Client + gRPC-Relay + Containerfile
│   ├── webui/                  # HTML/CSS/JS + nginx.conf + Containerfile
│   ├── db/                     # Init-Skripte (Schema + otel_monitor Rolle)
│   └── otel/                   # otel-collector-config.yaml
├── tests/
│   ├── unit/                   # Isolierte Unit-Tests (Decimal, Validierung, SOAP-Envelope/XXE, Trace-Propagation)
│   ├── integration/            # Async Flow Frontend(REST)→SOAP(202/Fault)→Backend→DB/MQ + WSDL-Check + OTel-Spans
│   └── e2e/                    # Playwright gegen laufenden Stack (/usr/bin/chromium-browser)
├── tmp/                        # Git-ignoriertes projektlokales Temp-/Cache-Verzeichnis
└── worktrees/                  # Git-ignorierte Feature-Worktrees (<git-root>/worktrees/<slug>)
```

### Qualitätsschranken & Tests
1. **Git-Hooks (`.githooks/` via Autohook) & Statische Analyse:**
   - `pre-push`: Blockiert direkte Pushes auf `main` technisch.
   - `commit-msg`: Prüft Conventional Commits (`feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `ci`).
   - `pre-commit`: `ruff check`, `ruff format --check`, `pyright`, `yamllint`, `taplo check`, `shellcheck`, JSON-Check, Hygiene- & Secret-Scan.
2. **Unit-Tests (`pytest tests/unit` + `bats`):**
   - Grundrechenarten, `Decimal`-Präzision (`0.1 + 0.2 == 0.3`), Maximal-10-Nachkommastellen-Regel, `0`-Regel (`x / 0` → Fehler, `0 + x` / `0 / x` → gültig), Festkomma-Formatierung ohne `1E+2`.
   - SOAP-Envelope-Serialisierung, `<soapenv:Fault>`-Parsing und **XXE-Abwehrtest** (`<!DOCTYPE ... ENTITY>` wird von `defusedxml` abgewiesen).
   - W3C-`traceparent`-Serialisierung, `bats`-Tests für `doctor.sh` & Hook-Schutz.
3. **Integrations-Tests (`pytest tests/integration`):**
   - Formale WSDL-Prüfung (`GET /ws/calculator.wsdl` ist wohlgeformtes WSDL 1.1 mit `SubmitCalculation`).
   - Asynchroner Gesamtfluss (`POST /api/calculate` → SOAP `SubmitCalculation` `202 Accepted` → DB-Write vor Redis-Stream → Abruf über `XREAD`), `<soapenv:Fault>` → `HTTP 422`, Fehlerweiterleitung bei DB-Ausfall (`status=error` → `502`), Top-10-Sortierung, zusammenhängender Trace-Baum im `InMemorySpanExporter`.
4. **E2E-Tests (`pytest tests/e2e` mit `playwright` & lokalem `/usr/bin/chromium-browser`, Profil unter `<git-root>/tmp/`):**
   - Prüft ausschließlich über den einzigen exponierten Port `http://localhost:8080`: `/api/health` (`200 OK`, inkl. `collector_healthy == True`).
   - Prüft horizontale Zweiteilung im Browser, führt `+`, `-`, `*`, `/` und >10 Rechnungen aus, verifiziert exakt 10 neueste Historieneinträge mit identischem Timestamp.
   - Verifiziert UI-Sperre/Fehlermeldung bei Division durch `0` (kein Historieneintrag).
   - Verifiziert über `/api/health` (intern abgefragte Collector-Metriken), dass `accepted_spans > 0` und `failed_spans == 0` gilt (Spans inklusive Browser/Nginx/Frontend/SOAP-Backend fehlerfrei an `oteltui` zugestellt).

---

## 7. Was den Spezialisten in der Umsetzung überlassen bleibt

- Konkrete visuelle Ausgestaltung, Farbgebung und Typografie der horizontal geteilten WebUI (`@designer`).
- Konkrete Startup-Backoff-Parameter und interne Modulschneidung innerhalb von `services/shared/`, `services/frontend/` und `services/backend/` (`@fixer`).
