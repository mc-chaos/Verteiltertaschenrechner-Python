# Threat-Model

[README](../README.md) → [docs/index.md](index.md) → **threat-model.md**

Dieses Dokument betrachtet die Bedrohungen der Architektur aus
[architecture.md](architecture.md) mit dem STRIDE-Gerüst. Es fasst die
bestehenden Schutzmaßnahmen und Restrisiken aus
[security.md](security.md), [auth.md](auth.md) und
[observability.md](observability.md) zusammen; die dortigen Details bleiben
maßgeblich. Das auth-spezifische Bedrohungsmodell steht ausführlich in
[auth.md](auth.md#bedrohungsmodell).

## 1. Zweck und Systemgrenze

Dieses Dokument benennt die Bedrohungen der Architektur und ihre
Gegenmaßnahmen. Es legt fest, was im Modell liegt und was nicht:

- **Im Modell:** der Compose-Stack aus [architecture.md](architecture.md):
  `webui`, `frontend`, `backend`, `calc-add`, `calc-sub`, `calc-mul`,
  `calc-div`, `db`, `mq`, `otel-collector`, `oteltui` sowie der optionale
  Debug-Exporter `otel-mcp`; die Netze `edge_net` und `core_net`, alle
  Datenflüsse, die Authentifizierung mit Session/CSRF/Tokens, die
  OTLP-Pfade und der Betrieb über den einzigen Host-Port auf Loopback.
- **Nicht im Modell:** das Host-Betriebssystem, die Podman-/Container-Runtime
  und der Kernel sowie die GitHub-Plattform selbst. Diese Bereiche werden in
  [security.md](security.md) nur als Restrisiko benannt; die
  Supply-Chain-Betrachtung der Images, Python-Pakete und Upstream-Quellen ist
  Teil dieses Modells (Abschnitt 6).

Die Systemgrenze folgt der Architektur in
[architecture.md](architecture.md); ändert sich diese, wird dieses Modell
mitgeändert (siehe Abschnitt 9).

## 2. Assets

Die Schutzziele sind Vertraulichkeit (V), Integrität (I) und Verfügbarkeit
(A). Die folgende Übersicht entspricht den Schutzgütern in
[security.md](security.md#threat-model) und [auth.md](auth.md#bedrohungsmodell):

| Schutzgut | Schutzziele | Ablage und Zugang |
|---|---|---|
| Benutzerkonten und Sessions | V, I | `users` und `sessions` in PostgreSQL; die rohe Session-ID nur im `HttpOnly`-Cookie, in der DB nur `id_hash` |
| Tokens (Browser-Session, CSRF, Workload- und Access-Tokens) | V, I | Session- und CSRF-Cookies im Browser; RS256-JWTs nur zwischen Diensten, kurzlebig und je Audience |
| Rechenhistorie (per User) | V, I | `calculations` mit `owner_sub`/`owner_name` in PostgreSQL |
| Secrets und Zugangsdaten | V | `config/local-secrets.conf` (PostgreSQL, Redis, Seed-Passwörter, OTLP-Client); versioniert wird nur `config/env-template` mit Platzhaltern |
| Telemetrie (Traces, Metriken, Logs) | V, I | Collector-Pipeline nach `oteltui`, optional zu `otel-mcp` |
| TLS-Schlüssel | V, I | `tmp/otlp-tls` (nicht versioniert) für die OTLP-Eingänge des Collectors; CA-Privatschlüssel host-only unter `tmp/otlp-tls-private/` |
| Integrität der Ergebnisse | I | `backend`, calcops und `db`: serverseitige Validierung, `NUMERIC`-Spalten, CHECK-Constraints |
| Agenten- und Berechtigungskonfiguration | V, I | `opencode.jsonc`, `.opencode/oh-my-opencode-slim.json`, `.githooks/`, `skills-lock.json` im Repository; `.bus` als Laufzeitzustand |
| Build- und CI-Umgebung | I | `.github/workflows/`, `pyproject.toml`, `uv.lock`, Containerfiles und feste Image-Tags |

## 3. Akteure und Angreifermodell

- **Anonymer Nutzer:** erreicht ohne Anmeldung nur die statische WebUI,
  `/healthz` und die Login-Route; keinen Zugang zu `/api/`-Daten.
- **Eingeloggter `user`:** darf rechnen und die eigenen Historieneinträge
  lesen.
- **`admin`:** verwaltet Konten und liest per Design fremde `done`/`error`-
  Einträge (Union der Historie); `timeout`-Einträge bleiben auch für Admin
  verborgen ([auth.md](auth.md#rollen-und-leseregeln-für-die-historie)).
- **Kompromittierter interner Dienst:** ein Container im `core_net` oder
  `edge_net`, der unter fremder Kontrolle steht; er erreicht benachbarte,
  unauthentifizierte Ports.
- **Angreifer aus dem Host-Loopback:** ein lokaler Prozess auf dem Host, der
  den vorgesehenen WebUI-Port (`https://localhost:8110`, `WEBUI_PORT`) oder
  den optionalen Debug-Host-Port `4319` (`otel-mcp`) erreicht. Die
  Restart-v2-Portveröffentlichung folgt in TASK-63.
- **Supply-Chain-Angreifer:** kompromittiert Images, Python-Pakete oder
  Upstream-Quellen (etwa `pg_otel`, `pg_otel`-Basis und Python-Pakete) vor
  dem Bau.
- **Fehlbediener:** ändert `LOOPBACK_BIND`/`WEBUI_PORT`, aktiviert den
  Debug-Exporter, setzt schwache lokale Secrets oder falsche Dateirechte.
- **Lokaler Bediener oder Entwickler-Agent mit Podman-/Host-Zugriff:** kann
  Container und Host steuern und ist damit ohnehin privilegiert; die
  Agenten-Schreibhoheit wird durch Hooks und native Permissions begrenzt
  ([agents.md](agents.md)).

## 4. Datenfluss-Diagramm mit Trust Boundaries

Das Datenfluss-Diagramm steht in [architecture.md](architecture.md) unter
[Architekturzeichnungen](architecture.md#architekturzeichnungen) und
[Datenflussdiagramm](architecture.md#datenflussdiagramm); es wird hier nicht
dupliziert. Die folgenden Netz- und Collector-Beziehungen beschreiben die
Zieltopologie; ihre Restart-v2-Stack-Einbindung folgt in TASK-63.

| Grenze | Verlauf | Datenfluss und Schutzmaßnahme |
|---|---|---|
| Host ↔ `webui` | vorgesehener Loopback-Zugang `https://localhost:8110`; Host-Mapping TASK-63 | Nginx-intern TLS auf `8080`; im Ziel-Stack Loopback-Bindung, CSP und Security-Header (`services/webui/nginx.conf`); `/api/` und OTLP-Pfade sind rate- und größenbegrenzt |
| `webui` (`edge_net`) ↔ `frontend` | `/api/*` und `/otel/v1/*` per Reverse-Proxy; Nginx-OTel-Exporter sendet gRPC an `frontend:4317` | `frontend` ist die einzige Session- und Token-Autorität; der Relay-Listener auf `4317` ist ein transparenter Klartext-Weiterleiter (kein TLS, kein Token) mit Ziel `otel-collector:4320`, vorgesehen für Nginx im `edge_net` |
| `frontend` ↔ `core_net` | `frontend` liegt in beiden Netzen und ist das kontrollierte Gateway | Netzsegmentierung; `backend` und calcops prüfen Tokens selbst (calcops: `aud=calcops`, Scope `invoke`) |
| Collector | `core_net` und `edge_net`; `4317`/`4318` mit TLS und OIDC, `4319` (`otlp/pg`) und `4320` (`otlp/nginx`) ohne Auth und ohne Host-Port | OIDC-Authenticator und TLS für die Haupteingänge, keine Host-Ports (`services/otel/otel-collector-config.yaml`) |
| `db`/`mq` | `db` und `mq` nur im `core_net` | DB-Zugriff der Anwendung als PostgreSQL-Init-Superuser (`POSTGRES_USER`); die einzige eingeschränkte Rolle ist `otel_monitor` (read-only über `pg_monitor`) für die Telemetrie; Redis-Passwort aus der Umgebung, keine Host-Ports |
| `oteltui` | OTLP-Senke im `core_net` | kein Host-Port, gehärteter Container ohne Capabilities |
| `otel-mcp` | Host-Loopback `4319` (Host-Port), nur bei aktivem Debug-Exporter | Loopback-Bindung, standardmäßig deaktivierter Toggle ([ADR-004](adr/ADR-004-otel-mcp-debug-exporter.md)) |
| Agenten-/Entwicklungsfläche | Git-Wurzel, Hooks, Agent-Bus, GitHub | `.githooks/` prüfen Commits und Rollen; native Permissions in `opencode.jsonc`; `.bus` ist Laufzeitzustand und nicht versioniert |

## 5. Komponentenliste

Jede Komponente aus [architecture.md](architecture.md#komponenten) erscheint
hier; ein Fehlen ist ein Befund gegen die Abnahme-Checkliste in
[abnahme.md](abnahme.md).

| Komponente | Verantwortung | In [architecture.md](architecture.md#komponenten) |
| --- | --- | --- |
| `webui` | Nginx mit statischen Assets, Reverse-Proxy, einziger Host-Port | ja |
| `frontend` | FastAPI REST-API, Session-/Token-Autorität (BFF), gRPC-Client, OTel-Gateway, gRPC-Relay, Redis-Reader | ja |
| `backend` | FastAPI-Health, gRPC-Server `CalculatorService`, Async-Worker, PostgreSQL-Insert, Redis-Publish, Dispatch an calcops | ja |
| `calc-add` | Addition per internem HTTP/JSON-Vertrag | ja |
| `calc-sub` | Subtraktion per internem HTTP/JSON-Vertrag | ja |
| `calc-mul` | Multiplikation per internem HTTP/JSON-Vertrag | ja |
| `calc-div` | Division per internem HTTP/JSON-Vertrag | ja |
| `db` | PostgreSQL 16.6 mit `pg_otel`, `calculations`, `users`, `sessions` | ja |
| `mq` | Redis 7 mit Streams | ja |
| `otel-collector` | OTLP-Receiver, Prozessoren, Exporter, Nginx-`stub_status`-Scraping | ja |
| `oteltui` | Terminal-UI für Traces, Metriken und Logs | ja |
| `otel-mcp` | optionaler Debug-Trace-Exporter auf Host-Loopback, standardmäßig aus | siehe [observability.md](observability.md#debugging-mit-otel-mcp) |

## 6. Bedrohungen je Komponente (STRIDE)

STRIDE-Kategorien, ausgeschrieben:

- **S**poofing – Identitätsvortäuschung
- **T**ampering – Manipulation von Daten
- **R**epudiation – Abstreiten einer Handlung
- **I**nformation Disclosure – Offenlegung von Informationen
- **D**enial of Service – Verfügbarkeitsangriff
- **E**levation of Privilege – Rechteausweitung

Die IDs `T1`, `T2`, … sind stabil und werden nie wiederverwendet; eine ID
bezeichnet genau eine Bedrohung und ist in Findings und Tasks referenzierbar.
Die Spalte `Zieltyp/Ziel` nennt einen der Typen Komponente, Datenfluss,
Zone/Boundary oder Gesamtsystem mit dem konkreten Namen. Die Spalte
`Gegenmaßnahme` verweist auf die IDs der Tabelle „Gegenmaßnahmen“.

| ID | Komponente | Zieltyp/Ziel | STRIDE | Bedrohung | Auswirkung | Gegenmaßnahme | Triage | Begründung | Status | Referenz |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `T1` | `frontend`, `backend` | Datenfluss: Authentifizierung | Spoofing | Fremde Identität über gefälschte Cookies oder Tokens | Zugriff auf fremde Konten und Historie | `C1`, `C2` | mindern | — | behandelt | [auth.md](auth.md#bedrohungsmodell) |
| `T2` | `frontend` | Komponente: `frontend` (`POST /api/login`) | Spoofing | Erraten von Zugangsdaten | Kontoübernahme | `C3` | mindern | — | behandelt | [auth.md](auth.md#bedrohungsmodell) |
| `T3` | `backend`, calcops, `db` | Datenfluss: Berechnung und Persistenz | Tampering | Manipulation von Auftrags- oder Ergebnisdaten | Falsche Ergebnisse oder fremde Zuordnung | `C4` | mindern | — | behandelt | [architecture.md](architecture.md#datenfluss) |
| `T4` | `otel-collector`, `oteltui` | Datenfluss: OTLP-Ingest | Tampering | Gefälschte Telemetrie | Irreführende Diagnose- und Betriebsdaten | `C5`, `C6` | akzeptieren | `4319`/`4320` und `oteltui` sind intern ohne Auth erreichbar; bewusst akzeptiert | akzeptiert | [security.md](security.md#threat-model) |
| `T5` | `otel-collector`, `frontend` | Datenfluss: OTLP-Ressourcen-Attribute | Tampering | Gefälschte Ressourcen-Attribute in OTLP-Telemetrie | Irreführung von Dashboards und Alarmen | `C5`, `C12` | akzeptieren | Für Phase 1 akzeptiert; Attribut-Allow-List bleibt Härtungsmaßnahme | akzeptiert | [security.md](security.md#threat-model) |
| `T6` | alle Dienste | Gesamtsystem: Supply Chain | Tampering | Kompromittierte Images oder Abhängigkeiten | Schadcode mit Rechten des Dienstes | `C7` | mindern | — | behandelt | [security.md](security.md#threat-model) |
| `T7` | `frontend`, `backend`, `db` | Datenfluss: Berechnung und Admin-Aktionen | Repudiation | Abstreiten von Berechnungen oder Admin-Aktionen | Keine belastbare Nachvollziehbarkeit | `C8` | mindern | — | behandelt | [security.md](security.md#threat-model) |
| `T8` | `frontend`, `db` | Datenfluss: `GET /api/history`, `GET /api/results/{id}` | Information Disclosure | Lesen fremder Historie | Offenlegung von Rechenergebnissen | `C9` | mindern | — | behandelt | [auth.md](auth.md#rollen-und-leseregeln-für-die-historie) |
| `T9` | Browser, Dienste | Datenfluss: Session-/CSRF-/Bearer-Tokens | Information Disclosure | Abgreifen von Session-, CSRF- oder Bearer-Tokens | Session-Übernahme oder Dienstaufrufe im Namen des Nutzers | `C10` | mindern | — | behandelt | [auth.md](auth.md#bedrohungsmodell) |
| `T10` | `db`, `mq`, alle Container | Zone/Boundary: `core_net` | Information Disclosure | Offenlegung von Secrets, DB- oder Redis-Zugang | Vollzugriff auf Daten und Konfiguration | `C11` | mindern | — | behandelt | [security.md](security.md#threat-model) |
| `T11` | `otel-collector`, `oteltui`, `otel-mcp` | Datenfluss: Telemetrie-Senken | Information Disclosure | Offenlegung von Telemetrie-Inhalten | Sensible Werte in Traces, Metriken oder Logs | `C12` | mindern | — | behandelt | [observability.md](observability.md#zentrale-redaction-und-datenklassifikation) |
| `T12` | `otel-collector` | Komponente: `otel-collector` (`8888`, `13133`) | Information Disclosure | Auslesen der Collector-Selbstmetriken und des Health-Endpoints | Pipeline- und Receiver-Namen sowie Zähler sichtbar; kein Schreibpfad | `C6` | akzeptieren | Kein Host-Port; als Restrisiko akzeptiert | akzeptiert | [security.md](security.md#threat-model) |
| `T13` | `webui`, `frontend` | Datenfluss: Browser- und Ingest-Pfade | DoS | Flut auf Browser- oder Ingest-Pfade | Ressourcen- und Verfügbarkeitsverlust | `C13` | mindern | — | behandelt | [security.md](security.md#threat-model) |
| `T14` | `otel-collector`, `oteltui`, `db`, `mq` | Zone/Boundary: `core_net` | DoS | Ressourcenerschöpfung im `core_net` | Überlastung von Collector, DB oder MQ | `C14` | mindern | — | behandelt | [security.md](security.md#threat-model) |
| `T15` | `frontend` | Datenfluss: Admin-Endpunkte | Elevation of Privilege | Ausweitung `user` → `admin` | Vollzugriff auf Konten, Rollen und fremde Historie | `C15` | mindern | — | behandelt | [auth.md](auth.md#bedrohungsmodell) |
| `T16` | alle Dienste | Komponente: Container-Runtime | Elevation of Privilege | Verlassen des Containers oder Rechteausweitung darin | Zugriff auf Host oder andere Container | `C16` | mindern | — | behandelt | [security.md](security.md#container-härtung-im-früheren-stack) |
| `T17` | Collector, `frontend`, `oteltui`, `webui` | Datenfluss: interne Endpunkte `4319`, `4320`, `4317`, `oteltui`, `stub_status` (`8081`) | Elevation of Privilege | Direktaufruf interner, ungeschützter Endpunkte | Einspeisen von Telemetrie oder Auslesen interner Daten | `C17` | akzeptieren | Keine Host-Ports und Netzsegmentierung; interne Erreichbarkeit bewusst akzeptiert | akzeptiert | [security.md](security.md#bewusste-und-verworfene-risiken) |
| `T18` | Compose, Loopback-Bindung, Debug-Toggle | Gesamtsystem: Betrieb | Elevation of Privilege | Fehlkonfiguration durch den Bediener | Exposition der WebUI oder zusätzliche Angriffsfläche | `C18` | mindern | — | behandelt | [security.md](security.md#threat-model) |

### Gegenmaßnahmen

Die IDs `C1`, `C2`, … sind stabil und werden nie wiederverwendet; sie sind in
Findings und Tasks referenzierbar. Eine Maßnahme darf mehrere Bedrohungen
nennen, und eine Bedrohung darf mehrere Maßnahmen haben. Die `Art` ist
`präventiv` (verhindert die Bedrohung), `detektiv` (erkennt sie) oder
`korrigierend` (behebt sie). Der `Status` ist `geplant`, `umgesetzt`,
`verifiziert` oder `verzichtet`.

| ID | Bedrohung (Tx) | Maßnahme | Art | Status | Owner | Nachweis |
| --- | --- | --- | --- | --- | --- | --- |
| `C1` | `T1` | Opake Session-ID mit serverseitigem Lookup über `id_hash`; `HttpOnly`, `SameSite=Lax` | präventiv | umgesetzt | `smith` | `services/frontend/app.py`, `tests/unit/test_auth_sessions.py` |
| `C2` | `T1` | RS256-JWTs je Audience; Prüfung von Signatur, `iss`, `exp`, `aud` und `typ=at+jwt` | präventiv | umgesetzt | `smith` | `tests/unit/test_auth_tokens.py`, `tests/unit/test_otlp_auth.py` |
| `C3` | `T2` | Argon2id, einheitliche `401`-Meldung, Login-Limit (5 Versuche/60 s, `429` mit `Retry-After`), allgemeines Gateway-Limit für `/api/` | präventiv | umgesetzt | `smith` | `tests/unit/test_auth_passwords.py`, `services/webui/nginx.conf` |
| `C4` | `T3` | Serverseitige Validierung (`parse_operand`, `Decimal`), `NUMERIC`- und CHECK-Constraints, gRPC/protobuf mit Pydantic-Validierung, Eigentümer aus Token/Session, Bearer-Prüfung in calcops (`aud=calcops`, `scope=invoke`) | präventiv | umgesetzt | `smith` | `tests/integration/test_distributed_flow_and_otel.py`, `docs/architecture.md` |
| `C5` | `T4`, `T5` | TLS und OIDC-Authenticator an den Collector-Eingängen `4317`/`4318`; Workload-Tokens nur für eingeloggte Sitzungen (`aud=otlp-collector`, `scope=otlp.export`) | präventiv | umgesetzt | `warden` | `services/otel/otel-collector-config.yaml`, `tests/unit/test_otlp_auth.py` |
| `C6` | `T4`, `T12` | Keine Host-Ports für Collector, `oteltui`, DB und MQ; Netzsegmentierung `edge_net`/`core_net`; gehärtete Container | präventiv | umgesetzt | `warden` | `podman-compose.yml`, `tests/unit/test_compose_topology.py` |
| `C7` | `T6` | Feste Version-Tags statt `:latest`, `uv.lock`, `pg_otel` aus festgelegtem Commit, `pre-commit`-Secret-Scan, `read_only`-Dateisysteme, Non-Root-UIDs | präventiv | umgesetzt | `warden` | `podman-compose.yml`, `.githooks/hooks/pre-commit/010-quality-checks` |
| `C8` | `T7` | Serverseitige Eigentümerzuordnung; pseudonyme Log-Felder (`user_id`, Rolle, Request-ID) | detektiv | umgesetzt | `smith` | `docs/architecture.md#datenmodell`, `docs/observability.md` |
| `C9` | `T8` | Rollenabhängige Leseregeln, Eigentümer serverseitig, einheitliche `404` für fremd/verborgen, `timeout` auch für Admin verborgen | präventiv | umgesetzt | `smith` | `tests/unit/test_history_read_rules.py`, `docs/auth.md#rollen-und-leseregeln-für-die-historie` |
| `C10` | `T9` | `HttpOnly`, `SameSite=Lax`, keine Tokens in JavaScript, Storage oder URLs; Dienst-Tokens kurzlebig (standardmäßig 60 s) | präventiv | umgesetzt | `smith` | `tests/unit/test_auth_sessions.py`, `tests/unit/test_auth_tokens.py` |
| `C11` | `T10` | Keine Host-Ports, Redis-Passwort aus der Umgebung, `config/local-secrets.conf` git-ignoriert; `otel_monitor` (nur `pg_monitor`) nur für Telemetrie | präventiv | umgesetzt | `warden` | `config/env-template`, `.gitignore`, `docs/security.md` |
| `C12` | `T5`, `T11` | `/healthz`-Filter, zentrale Redaction (`attributes/redact`, `transform/redact`), TLS und OIDC auf den Haupteingängen, Debug-Exporter standardmäßig aus | präventiv | umgesetzt | `warden` | `services/otel/otel-collector-config.yaml`, `docs/observability.md#zentrale-redaction-und-datenklassifikation` |
| `C13` | `T13` | Nginx `limit_req` mit `30r/s` und `burst=60` je Zone; `256 KiB`; nur `POST` auf OTLP-Ingest; Worker-Semaphore (16 gleichzeitig, 128 wartend) mit `503` | präventiv | umgesetzt | `warden` | `services/webui/nginx.conf`, `services/backend/app.py` |
| `C14` | `T14` | `memory_limiter` (128 MiB), Batch-Prozessor, Healthchecks, `read_only` und Capability-Verzicht | präventiv | umgesetzt | `warden` | `services/otel/otel-collector-config.yaml`, `podman-compose.yml` |
| `C15` | `T15` | Rolle je Request aus `users`, Admin-Check, CSRF, Selbst-Aussperrung mit `400`, Session-Invalidierung bei Rollen-, Status- oder Passwortänderung | präventiv | umgesetzt | `smith` | `tests/unit/test_admin_users_api.py`, `tests/unit/test_auth_users.py` |
| `C16` | `T16` | Non-Root-UIDs, `read_only`, `cap_drop: ALL`, `no-new-privileges`, SELinux-Label | präventiv | umgesetzt | `warden` | `podman-compose.yml`, `tests/unit/test_compose_topology.py` |
| `C17` | `T17` | Netzsegmentierung, keine Host-Ports; `stub_status` nur unter exakter Location, übrige Pfade `404`; OTLP-Ingest am Gateway begrenzt | präventiv | umgesetzt | `warden` | `tests/unit/test_otlp_auth.py`, `services/webui/nginx.conf` |
| `C18` | `T18` | Dokumentierte Defaults, Debug-Exporter standardmäßig aus; Abweichungen sind in `security.md` bewusst dokumentiert | präventiv | umgesetzt | `governance` | `docs/security.md`, `docs/observability.md` |

Statuswerte:

- `behandelt` – Gegenmaßnahme umgesetzt und nachgewiesen
- `akzeptiert` – Risiko bewusst akzeptiert (siehe Abschnitt 7)
- `offen` – noch keine Gegenmaßnahme umgesetzt

Triagewerte:

- `offen` – Entscheidung steht noch aus
- `akzeptieren` – Risiko bewusst akzeptiert
- `mindern` – durch eine Gegenmaßnahme reduzieren
- `delegieren` – Verantwortung an einen anderen Bereich übertragen
- `eliminieren` – Bedrohung durch Entfernen der Angriffsfläche beseitigen

## 7. Restrisiken und akzeptierte Risiken

Für jedes akzeptierte Risiko werden Begründung, Auswirkungen und
Verantwortlicher dokumentiert. Die `Restbewertung` ist `niedrig`, `mittel`
oder `hoch`; die `Entscheidung` ist `akzeptieren`, `übertragen`, `vermeiden`
oder `mindern`. Das `Review-Datum` legt fest, bis wann die Entscheidung erneut
geprüft wird; wo kein Termin festgelegt ist, steht `nicht festgelegt`.

| Risiko | Restbewertung | Entscheidung | Begründung | Verantwortlicher | Review-Datum | Referenz |
| --- | --- | --- | --- | --- | --- | --- |
| Kein TLS-Zwang lokal; `Secure`-Cookie nur über TLS | mittel | akzeptieren | In der Entwicklung zählt der Loopback-Zugang; TLS-Terminierung bleibt Härtungsmaßnahme für gehärteten Betrieb | `warden` | nicht festgelegt | [auth.md](auth.md#restrisiken-und-offene-punkte) |
| `otlp/pg` auf `4319` ohne Authentifizierung | niedrig | akzeptieren | `pg_otel` kann keine kurzlebigen OIDC-Tokens erneuern; Port nie am Host veröffentlicht, nur für `pg_otel` im `core_net` gedacht | `warden` | nicht festgelegt | [observability.md](observability.md#otlp-authentifizierung) |
| `otlp/nginx` auf `4320` ohne Authentifizierung und TLS; gRPC-Relay auf `4317` als Klartext-Weiterleiter | mittel | akzeptieren | Nginx-Exporter kann weder TLS noch OIDC-Tokens erneuern; Port nie am Host veröffentlicht, erreichbar aus `core_net` und `edge_net` | `warden` | nicht festgelegt | [ADR-012](adr/ADR-012-collector-edge-net-and-otlp-tls.md) |
| Workload-Token-Abruf per Klartext-HTTP (`http://frontend:8000/auth/workload-token`) | mittel | akzeptieren | Tokens sind kurzlebig (60 s), `frontend` hat keinen Host-Port, Verkehr bleibt auf `core_net`/`edge_net`; Client-Secret ist langlebig | `warden` | nicht festgelegt | [auth.md](auth.md#restrisiken-und-offene-punkte) |
| Collector im `edge_net` und `stub_status` auf `8081` | niedrig | akzeptieren | Erforderlich für Nginx-Performance-Metriken; `8081` nicht am Host veröffentlicht, Location exakt begrenzt | `warden` | nicht festgelegt | [security.md](security.md#bewusste-und-verworfene-risiken) |
| Loopback-Bindung als einzige Host-Fläche | niedrig | akzeptieren | Kleinste sinnvolle Exposition; Verantwortung für abweichende `LOOPBACK_BIND`-Konfiguration liegt beim Bediener | `warden` | nicht festgelegt | [security.md](security.md#bewusste-und-verworfene-risiken) |
| Kein Replay-Schutz für Dienst-Tokens; kein mTLS | mittel | akzeptieren | Kurze TTL begrenzt das Fenster; eine `jti`-Denylist bräuchte zusätzlichen Zustand | `smith` | nicht festgelegt | [auth.md](auth.md#restrisiken-und-offene-punkte) |
| Fehlende Least-Privilege-DB-Rollen für die Anwendung; `frontend`/`backend` verbinden sich als PostgreSQL-Init-Superuser | mittel | mindern | Getrennte Least-Privilege-App-Rollen sind offene Härtungsmaßnahme; `env_file` reicht die gesamte lokale Konfiguration an mehrere Dienste | `warden` | nicht festgelegt | [security.md](security.md#threat-model) |
| Namensbasierte Redaction entfernt keine sensiblen Werte aus freiem Text oder unauffälligen Attributen; `oteltui` und `otlp/pg`/`otlp/nginx` ohne Auth | mittel | akzeptieren | Redaction ist dokumentiert und ausreichend für die lokale Entwicklung; `oteltui` ohne dokumentierte Authentifizierung | `warden` | nicht festgelegt | [observability.md](observability.md#zentrale-redaction-und-datenklassifikation) |
| Kein MFA, keine Selbstregistrierung, kein Passwort-Reset | niedrig | akzeptieren | Bewusste Phase-1-Abgrenzung; Passwortsicherheit hängt an Argon2id und Geheimhaltung von `config/local-secrets.conf` | `governance` | nicht festgelegt | [auth.md](auth.md) |
| Debug-Exporter `otel-mcp` | niedrig | akzeptieren | Standardmäßig aus und nur auf Host-Loopback; Aktivierung ist temporärer Debugging-Zustand | `warden` | nicht festgelegt | [ADR-004](adr/ADR-004-otel-mcp-debug-exporter.md) |
| Keine dokumentierte Signatur-/SBOM-Prüfung der Images und Pakete | mittel | akzeptieren | Feste Tags, `uv.lock` und `pg_otel`-Commit pinnen die Herkunft; ein kompromittiertes Upstream-Image/Paket läuft mit den Rechten des Dienstes | `warden` | nicht festgelegt | [security.md](security.md#threat-model) |

## 8. Annahmen

Akzeptierte Risiken beruhen oft auf Annahmen; diese Tabelle macht die
Annahmen sichtbar, damit ihr Wegfall erkannt und neu bewertet werden kann.

| Annahme | Gültigkeit | Auswirkung bei Wegfall | Owner |
| --- | --- | --- | --- |
| Der Stack läuft lokal auf Loopback und ist kein öffentlich erreichbarer Dienst | solange `LOOPBACK_BIND` Loopback bleibt | Exposition der WebUI; TLS-Terminierung und Auth-Härtung nötig | `warden` |
| `config/local-secrets.conf` ist durch Host-Dateirechte geschützt und wird nicht versioniert | solange Dateirechte und `.gitignore` gelten | Preisgabe von DB-, Redis-, Seed- und OTLP-Client-Secrets | `warden` |
| Interne Netze (`edge_net`, `core_net`) werden nur von den Compose-Diensten geteilt | solange keine fremden Container/Prozesse im Netz laufen | Interne unauthentifizierte Endpunkte (`4319`, `4320`, `4317`, `oteltui`) werden erreichbar | `warden` |
| Workload-Tokens und Access-Tokens sind kurzlebig und je Audience gebunden | solange TTL-Konfiguration unverändert gilt | Größeres Replay-Fenster bei abgegriffenen Tokens | `smith` |
| Browser und Nginx sprechen ohne TLS über Loopback | solange lokal ohne TLS-Terminierung betrieben wird | `Secure`-Attribut fehlt; Klartext auf dem Loopback-Pfad lesbar durch lokale Prozesse | `warden` |
| Die Agenten-Schreibhoheit wird durch Hooks und native Permissions begrenzt | solange Hooks installiert und Permissions unverändert sind | Fehlgeschlagene Schranke gegen unbefugte Änderungen im Repository | `governance` |

## 9. Pflege

Dieses Dokument wird bei jeder Architektur- oder Datenflussänderung
aktualisiert, spätestens wenn sich Komponenten, Trust Boundaries oder
Assets in [architecture.md](architecture.md) ändern. Bei jeder Änderung
wird geprüft:

- Erscheint jede Komponente aus [architecture.md](architecture.md#komponenten)
  in Abschnitt 5?
- Sind neue Bedrohungen in Abschnitt 6 aufgenommen und bewertet?
- Sind Restrisiken in Abschnitt 7 begründet, verantwortet und mit
  Review-Datum oder dem Vermerk `nicht festgelegt` versehen?
- Sind die Annahmen in Abschnitt 8 weiterhin gültig und ist ihre
  Auswirkung bei Wegfall dokumentiert?
- Stimmen die Einträge mit [security.md](security.md) und
  [auth.md](auth.md#bedrohungsmodell) überein?
