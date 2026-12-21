# Design-Spezifikation: Berechnungs-Microservices (calcops)

- **Datum:** 2026-12-09
- **Geltungsbereich:** Ergänzung der bestehenden Spezifikation.
- **Basis:** Commit `807db0c`
- **Hinweis (2026-12-21):** Der hier beschriebene SOAP-Vertrag zwischen `frontend`
  und `backend` ist durch [ADR-013](../../adr/ADR-013-grpc-statt-soap.md) abgelöst;
  die calcops-Entscheidungen bleiben gültig.

---

## 1. Zielsetzung

Das Backend berechnet das Ergebnis künftig nicht mehr selbst. Es leitet gültige
Berechnungen an einen von vier internen Microservices weiter: Addition,
Subtraktion, Multiplikation oder Division. Die Services verwenden denselben
HTTP/JSON-Vertrag und ein gemeinsames Image.

Der externe SOAP-Vertrag bleibt unverändert: `SubmitCalculation` wird weiterhin
mit HTTP `202 Accepted` bestätigt; die WSDL bleibt unter
`/ws/calculator.wsdl` verfügbar. Eingabevalidierung, Persistenz und
Ergebnisbereitstellung bleiben Aufgaben des Backends beziehungsweise des
bestehenden Datenflusses.

## 2. Berechnungsfluss und verbindliche Reihenfolge

1. Das Backend validiert den SOAP-Auftrag wie bisher. Dazu gehören die
   Operator-Whitelist (`+`, `-`, `*`, `/`), der Zahlenbereich, höchstens zehn
   Nachkommastellen und die Ablehnung einer Division durch null.
2. Ein gültiger Auftrag wird weiterhin mit HTTP `202 Accepted` angenommen. Der
   Worker ruft anschließend den passenden calcops-Service auf.
3. Bei erfolgreicher Antwort konvertiert das Backend den Ergebnis-String für
   den DB-Insert zu `Decimal`. Es persistiert zuerst und veröffentlicht erst
   nach erfolgreichem DB-Commit den Erfolgs-Stream.
4. Der Ergebnis-String des Services wird für den Berechnungsdatensatz und den
   MQ-Payload unverändert weitergereicht. Es gibt keine erneute Formatierung.
5. Scheitert die Berechnung oder der Dispatch, wird nichts persistiert und kein
   Erfolgs-Payload veröffentlicht. Das Backend veröffentlicht stattdessen den
   bestehenden Fehler-Stream; das Frontend antwortet darauf mit HTTP `502`.

Die bestehende Zeitstempel-Quelle und das vorhandene Nachrichtenmodell bleiben
unverändert. Der Worker importiert `compute_result` nicht mehr;
`format_utc_timestamp` aus `services/shared/decimal_math.py` wird weiterhin
verwendet.

## 3. Vertrag der calcops-Services

Der folgende Vertrag gilt identisch für alle vier Services.

### 3.1 Netzwerk und Endpunkte

| Operator | Container-/DNS-Name im `core_net` |
|---|---|
| `+` | `calc-add` |
| `-` | `calc-sub` |
| `*` | `calc-mul` |
| `/` | `calc-div` |

Die Services sprechen intern HTTP/1.1 mit JSON auf Port `8002`. Sie erhalten
keinen Host-Port.

- `POST /compute` nimmt genau die Felder `operand_a` und `operand_b` entgegen.
- `GET /healthz` ist der Liveness-Endpunkt.

Beispiel für einen Request:

```json
{"operand_a": "12.5", "operand_b": "4"}
```

Beide Operanden sind Strings in Festkommaschreibweise, ohne Exponent.
Erfolgreiche Berechnung antwortet mit HTTP `200`:

```json
{"result": "50"}
```

`result` ist bereits durch `format_decimal_fixed` aus
`services/shared/decimal_math.py` formatiert: höchstens zehn Nachkommastellen,
`ROUND_HALF_UP`, keine nachgestellten Nachkomma-Nullen und keine
wissenschaftliche Notation. Das Backend übernimmt diesen String unverändert,
damit API und Datenbank denselben Wert liefern.

### 3.2 Eingabeprüfung und Fehlerantworten

Der Service prüft Operand-Strings anhand derselben Zahlenregeln wie das
Backend. Eine neue öffentliche Funktion in
`services/shared/decimal_math.py` validiert einen Operanden-String und liefert
ein `Decimal`. Bestehende Funktionen in diesem Modul werden nicht verändert.
Diese Prüfung ist die zweite Validierungsstufe; maßgeblich bleibt die
Validierung im Backend.

Fehlerantworten verwenden JSON der Form:

```json
{"error": {"code": "INVALID_INPUT", "detail": "<deutsche Meldung>"}}
```

- **HTTP `422`, `INVALID_INPUT`:** Ungültiger Operand (NaN, Infinity, kein
  String, mehr als zehn Nachkommastellen oder Betrag größer als `1e12`) sowie
  unbekannte oder fehlende Felder.
- **HTTP `422`, `DIVISION_BY_ZERO`:** Der Divisions-Service erhält
  `operand_b == 0`; dies ist Defense in Depth, da das Backend den Fall bereits
  ablehnt.
- **HTTP `400`:** Nicht wohlgeformtes JSON.
- **HTTP `404`:** Unbekannter Pfad.
- **HTTP `405`:** Falsche HTTP-Methode.

Die deutschen `detail`-Texte sind verbindlich:

- Bei ungültigem Operanden:
  > operand_a und operand_b müssen endliche Dezimalzahlen mit höchstens 10
  > Nachkommastellen im Bereich [-1e12, 1e12] sein.
- Bei fehlenden oder unbekannten Feldern:
  `Der Request-Body darf genau operand_a und operand_b enthalten.`
- Bei Division durch null:
  `Division durch Null ist nicht erlaubt.`
- Bei nicht wohlgeformtem JSON:
  `Der Request-Body ist kein gültiges JSON.`

Der Request-Body darf keine anderen Felder als `operand_a` und `operand_b`
enthalten.

`GET /healthz` antwortet mit HTTP `200` und `{"status": "ok"}`. Aufrufe dieses
Endpunkts erzeugen keine Server-Spans.

### 3.3 Prozesskonfiguration

Der Operator ist pro Prozess festgelegt und wird nicht im Request übertragen.

- `CALC_OPERATOR` ist Pflicht; erlaubt sind `+`, `-`, `*`, `/`.
- `CALC_PORT` ist der Port; Standardwert `8002`.
- `OTEL_SERVICE_NAME` hat je Service einen Standardwert:
  `calculator-add`, `calculator-sub`, `calculator-mul` oder `calculator-div`.
- `OTEL_EXPORTER_OTLP_ENDPOINT` ist im Stack
  `http://otel-collector:4317`.

Fehlt `CALC_OPERATOR` oder ist der Wert ungültig, startet der Service nicht und
bricht mit folgender Fehlermeldung ab:

`CALC_OPERATOR muss genau einer der Werte +, -, * oder / sein.`

### 3.4 OpenTelemetry

Jeder Service verwendet FastAPI-Server-Instrumentierung, ausgenommen
`/healthz`. Innerhalb des Requests wird ein Span `calculator.compute` mit den
Attributen `calculation.operator` und `calculation.service` erzeugt. Die
Werte von `calculation.service` sind die Container- beziehungsweise DNS-Namen
des jeweiligen Ziel-Service: `calc-add`, `calc-sub`, `calc-mul` oder `calc-div`.

Zu exportierende Metriken:

- Counter `calculator.calcops.computations` mit den Labels `operator` und
  `status`. Für `status` sind ausschließlich `ok` und `error` erlaubt.
- Histogramm `calculator.calcops.compute.duration` in Millisekunden.

Logs werden über den bestehenden `OtelStdlibLoggingHandler` exportiert. Der
Trace-Kontext wird vom Backend über den W3C-Header `traceparent` übernommen.

## 4. Backend-Dispatch

### 4.1 Client und Ergebnisverarbeitung

Ein neues Modul `services/backend/calc_client.py` enthält ein Protokoll und eine
HTTP-Implementierung. Der Client erhält einen `httpx.AsyncClient` sowie ein
Mapping von Operatoren auf Endpunkt-URLs. Damit können Tests einen
ASGI-Transport injizieren.

Der Worker ruft
`await client.compute(operator, operand_a, operand_b)` auf und erhält einen
formatierten Ergebnis-String. Dieser String wird:

- für den DB-Insert zu `Decimal` konvertiert;
- für den Berechnungsdatensatz und den MQ-Payload exakt unverändert verwendet.

### 4.2 Endpunkt- und Retry-Konfiguration

| Variable | Standardwert |
|---|---|
| `CALC_SERVICE_ADD_URL` | `http://calc-add:8002/compute` |
| `CALC_SERVICE_SUB_URL` | `http://calc-sub:8002/compute` |
| `CALC_SERVICE_MUL_URL` | `http://calc-mul:8002/compute` |
| `CALC_SERVICE_DIV_URL` | `http://calc-div:8002/compute` |
| `CALC_CLIENT_MAX_ATTEMPTS` | `3` (erlaubter Bereich: `1` bis `3`) |

`CALC_CLIENT_MAX_ATTEMPTS` muss eine Ganzzahl von `1` bis `3` sein. Ein
fehlender, nicht ganzzahliger oder außerhalb dieses Bereichs liegender Wert
bricht den Backend-Start mit einer klaren deutschen Fehlermeldung ab. Bei
`1` Versuch entfällt der Backoff. Die Budget-Garantie gilt für die erlaubten
Werte bis einschließlich `3`.

Zeitlimits pro Versuch:

| Phase | Zeitlimit |
|---|---:|
| Connect | `0,4 s` |
| Read | `0,8 s` |
| Write | `0,8 s` |
| Pool | `0,4 s` |

Pro Versuch gelten zusätzlich zu den Phasen-Timeouts eine harte Obergrenze von
`1,2 s` mit `asyncio.timeout(1.2)` (Python 3.12). Nach dem ersten Fehlversuch
beträgt der Backoff `150 ms`, nach dem zweiten `400 ms`. Wiederholt wird
ausschließlich bei Transportfehlern, Zeitüberschreitungen und Antworten mit
HTTP-Status `5xx`. Auf `4xx` wird nicht erneut versucht.

Das Frontend wartet höchstens fünf Sekunden (`XREAD BLOCK 5000`) auf das
Ergebnis. Bei drei Versuchen beträgt die harte Obergrenze einschließlich beider
Backoffs `3 × 1,2 s + 0,15 s + 0,4 s = 4,15 s`; sie bleibt damit unter dem
Budget von `4,5 s`. Ein Test muss prüfen, dass die Summe aus Versuchen und
Backoff `4,5 s` nicht übersteigt.

### 4.3 Fehlerabbildung

Wenn alle Versuche ausgeschöpft sind oder der Service mit `4xx` antwortet,
wirft der Client einen Fehler. Eine `4xx`-Antwort wird nicht wiederholt und
wie ein interner Fehler behandelt. Der Worker verwendet wie beim heutigen
Rechenfehler `error_code=INTERNAL_ERROR` und die Detailmeldung
`Berechnung fehlgeschlagen`:

- `publish_error` mit dieser Fehlerkennung und Detailmeldung;
- kein DB-Eintrag;
- kein Erfolgs-Payload.

Das Frontend antwortet auf den Fehler-Stream mit HTTP `502`.

Der SOAP-Auftrag bleibt davon unberührt: Ein zuvor gültiger Auftrag wurde
bereits mit HTTP `202 Accepted` angenommen; das Ergebnis beziehungsweise der
Fehler wird über den bestehenden MQ-Fluss geliefert.

### 4.4 Backend-OpenTelemetry und Healthcheck

Der bisherige Span `calculator.compute` wird in den calcops-Service verlagert.
Das Backend erzeugt stattdessen einen Span `calculator.dispatch` mit den
Attributen:

- `calculation.id`;
- `calculation.operator`;
- `calculation.service` mit dem Container-Namen des Ziel-Service.

Die httpx-Instrumentierung wird im Backend aktiviert. Die bestehenden Metriken
`calculator.backend.calculations` und
`calculator.backend.compute.duration` behalten ihre Namen; die Dauer umfasst
künftig auch die Weiterleitung.

Der Backend-Endpunkt `/healthz` bleibt unverändert und prüft weiterhin nur
Datenbank und MQ. Ein Ausfall eines calcops-Service darf den Stack nicht
ungesund machen. Jeder calcops-Service erhält einen eigenen Compose-Healthcheck.

## 5. Container und Betrieb

### 5.1 Gemeinsames Image

Ein gemeinsames Image wird aus `services/calcops/Containerfile` gebaut, nach
dem Muster von `services/backend/Containerfile`:

- Basisimage `python:3.12-slim`;
- exakt gepinnte Abhängigkeiten;
- `COPY` von `pyproject.toml`, `services/__init__`, `services/shared` und
  `services/calcops`;
- UID `10001` und `USER 10001`;
- `EXPOSE 8002`;
- Startbefehl:
  `uvicorn services.calcops.app:create_calcops_app --factory`.

### 5.2 Compose-Dienste

Compose erhält vier Dienste (`calc-add`, `calc-sub`, `calc-mul`, `calc-div`)
mit dem gemeinsamen Image. Jeder Dienst liegt im `core_net`, verwendet seinen
festen `CALC_OPERATOR` und erhält keinen Host-Port.

Die Dienste werden wie das Backend gehärtet:

- `read_only: true`;
- `tmpfs: /tmp`;
- `cap_drop: [ALL]`;
- `no-new-privileges: true`;
- `env_file: config/local-secrets.conf`;
- Healthcheck über Python `urllib` gegen `/healthz` auf Port `8002`;
- `depends_on` auf `otel-collector` mit `condition: service_started`;
- `restart: unless-stopped`.

Das Backend erhält `depends_on` auf alle vier Rechen-Services mit
`condition: service_healthy`.

Die vorhandenen Collector-Filter für `/healthz` greifen generisch; in der
Umsetzung ist zu prüfen, ob sie ohne Erweiterung auch die calcops-Services
abdecken. `scripts/stack-up.sh` und `scripts/stack-down.sh` zählen keine
Container und benötigen deshalb dafür keine Anpassung. Zu prüfen sind
`scripts/doctor.sh` (Pflichtdateien und Kernimporte) und `pyproject.toml`
(Laufzeitabhängigkeiten).

## 6. Tests und Umsetzungsvorgehen

Es gilt weiterhin TDD: zuerst fehlschlagende Tests, dann die minimale
Implementierung, anschließend Refactoring.

### Neue Unit-Tests

- `tests/unit/test_calcops_api.py`:
  - Erfolg für jeden Operator;
  - Formatierung, einschließlich `0.1 + 0.2 == 0.3`;
  - ungültige Eingaben, Division durch null und unbekannte Felder;
  - `404`, `405` und Healthcheck;
  - Service-Spans und Metriken.
- `tests/unit/test_calc_client.py`:
  - Weiterleitung für jeden Operator;
  - Retry bei Transportfehlern und `5xx`;
  - kein Retry bei `4xx`;
  - Zeitüberschreitung und Fehlerabbildung;
  - Einhaltung des Zeitbudgets unter `4,5 s`.

### Anzupassende Tests

- `tests/unit/test_backend_soap.py`: keine lokale Berechnung mehr,
  injizierter Client und weiterhin DB-Insert vor MQ-Publish.
- `tests/integration/test_distributed_flow_and_otel.py`: calcops-Apps über
  ASGI-Transport einbinden und den durchgängigen Trace über Backend und Service
  prüfen.

### Unveränderte Tests

- `tests/e2e/test_stack_playwright.py`;
- `tests/unit/test_decimal_math.py`.

## 7. Nicht-Ziele

- Keine Änderung am SOAP-Vertrag, an der WebUI oder am Frontend.
- Keine Authentifizierung und kein Formelparser.
- Kein GitHub-Remote.
- Kein Berechnungspfad, der die calcops-Microservices umgeht.
