# Authentifizierung, Rollen und per-User-Historie

Dieses Dokument beschreibt das Auth-Konzept des Projekts: Anmeldung über das
Frontend (BFF), Rollen `admin`/`user`, getrennte Historie je Nutzer und
kurzlebige Bearer-Tokens für die internen Dienstaufrufe. Es fasst die
[Design-Spezifikation](superpowers/specs/2026-12-15-auth-multiuser-design.md),
[PDR-001](pdr/PDR-001-auth-rollen-und-per-user-historie.md),
[ADR-009](adr/ADR-009-lokale-session-auth-und-token-aussteller.md),
[ADR-010](adr/ADR-010-session-store-postgresql.md) und
[ADR-011](adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md) zusammen und trennt
ausdrücklich zwischen bereits umgesetztem Verhalten und offenen Punkten
(siehe [Umsetzungsstand](#umsetzungsstand)). Die allgemeinen
Sicherheitsregeln des Stacks stehen in [`security.md`](security.md).

## Überblick und Ziele

Das Projekt war ursprünglich anonym: Jede Person konnte rechnen, und die
Historie war eine gemeinsame Liste aller Einträge. Mit Multi-User-Auth gilt:

- **Anmeldung** über Benutzername und Passwort gegen einen lokalen
  Benutzer-Store in PostgreSQL. Das Frontend ist dabei BFF und
  Session-Inhaber.
- **Zwei Rollen:** `admin` und `user`. Konten und Rollen führt die Tabelle
  `users`; Passwörter werden nur als Argon2id-Hash gespeichert.
- **Historie je Nutzer:** Der Eigentümer eines Eintrags wird serverseitig aus
  der geprüften Identität abgeleitet, nie aus einem Client-Feld. Die
  Leseregeln hängen von der Rolle ab (Abschnitt [Konzept](#konzept)).
- **Dienst-interne Absicherung:** Browser-Endpunkte, der gRPC-Aufruf
  Frontend → Backend, die Aufrufe Backend → calcops und der OTLP-Eingang
  werden geschützt. Dafür stellt das Frontend als lokaler Token-Aussteller
  kurzlebige RS256-JWTs mit je einer Audience pro Empfänger aus.
- **Health-Endpunkte bleiben ohne Authentifizierung erreichbar** und liefern
  keine sensiblen Daten.

Nicht in Phase 1 enthalten sind ein externer Identity Provider, SSO,
OAuth/OIDC-Login-Flow, mTLS zwischen Diensten, TLS-Zwang in der lokalen
Entwicklung, Self-Service-Registrierung, Passwort-Reset per E-Mail und
Mehr-Faktor-Authentifizierung. Der dienst-interne Token-Vertrag ist so
geschnitten, dass ein späterer Wechsel auf einen externen OIDC-Issuer die
Prüflogik der Empfänger (Signatur über JWKS, `iss`, `exp`, `aud`, `typ`) nicht
grundsätzlich neu erfinden muss; die Entscheidung steht in ADR-009.

## Konzept

### Authentifizierung und Autorisierung

**Authentifizierung** (wer ist die Person?) erfolgt im Browser ausschließlich
über die Session: `POST /api/login` prüft Benutzername und Passwort gegen
`users`. Unbekannter Nutzer, deaktivierter Nutzer und falsches Passwort
antworten einheitlich mit `401` und der Meldung „Anmeldung fehlgeschlagen.“,
ohne zu offenbaren, ob der Nutzer existiert. Das Login-Schema erlaubt nur
`username` und `password`; unbekannte Felder werden abgewiesen.

**Autorisierung** (was darf diese Identität?) entscheidet danach je
Endpunkt: Die Rolle kommt aus der `users`-Zeile (die Session-Abfrage joint
sie bei jedem Request mit), der Eigentümer `owner_sub` wird aus der
geprüften Identität gesetzt. Für dienst-interne Aufrufe leiten die Empfänger
den Eigentümer aus dem verifizierten Token ab — das Backend setzt
`owner_sub`/`owner_name` aus `sub`/`name` des Tokens und ignoriert jede
Client-Angabe.

### Rollen und Leseregeln für die Historie

- **`user`:** sieht die neuesten 10 **eigenen** Einträge, neueste zuerst
  (`created_at DESC, id DESC`). Fremde Einträge sind in der Liste nicht
  sichtbar.
- **`admin`:** sieht in der Historie die **Union der neuesten 10 Einträge je
  Nutzer**, insgesamt höchstens 30 Zeilen. Das ist eine reine
  Anzeige-Grenze, keine Retention: Gelöscht wird dadurch nichts, und
  `admin`-Einträge werden nicht automatisch getrimmt.
- **Einzelabruf** `GET /api/results/{id}`: Der Eigentümer liest seinen
  Eintrag immer. Fremde `done`- und `error`-Einträge sind nur für `admin`
  lesbar; fremde `timeout`-Einträge sind auch für `admin` nicht lesbar.
  Jeder Fehlschlag — nicht vorhanden, fremd oder verborgen — antwortet mit
  derselben `404` in gleicher Struktur, sodass die Existenz fremder
  Einträge nicht offengelegt wird. Die Prüfung erfolgt serverseitig.
- **Retention:** Die Anzeigegrenzen begrenzen nur die Darstellung. Eine
  automatische Lösch-Retention ist in Phase 1 bewusst nicht umgesetzt
  (Entscheidung mit TASK-27.3): Einträge bleiben erhalten, auch jenseits der
  neuesten 10; eine Löschung über die Anwendung ist nicht vorgesehen.

Herrenlose Alt-Einträge ohne Eigentümer werden per Migration dem historischen
Platzhalter `admin` zugeordnet (Migrationen 001 und 003, siehe
[Datenmodell](#datenmodell)); nichts wird dabei gelöscht oder verborgen.

### Session statt Access-Token im Browser

Der Browser erhält **nie ein Access-Token** — keine Token in JavaScript,
`localStorage`/`sessionStorage`, URLs oder Request-Bodies öffentlicher
Aufrufe. Er hält nur eine opake, zufällige Session-ID als Cookie
(`calc_session`):

- Cookie-Attribute: `HttpOnly`, `SameSite=Lax`, `Path=/`; das Attribut
  `Secure` wird nur gesetzt, wenn die Anfrage über TLS ankommt.
- Die Session ist serverseitig in PostgreSQL (`sessions`). Gespeichert wird
  nur der SHA-256-Hash der Session-ID (`id_hash`), nicht die rohe ID; ein
  Leak der Tabelle legt daher keine verwendbaren Session-IDs offen.
- Lebensdauer: absolute Obergrenze (12 h, über `expires_at`) und
  Inaktivitätsgrenze (30 min, über `last_seen`) werden bei jedem Zugriff
  serverseitig geprüft; abgelaufene Sessions werden gelöscht. Ein noch
  vorhandenes Cookie ohne gültige Datenbankzeile ist ungültig.
- Der Logout beendet die aktuelle Session und löscht beide Cookies.
  Rollenwechsel, Deaktivierung und Passwortänderung über die
  Admin-Endpunkte zerstören dagegen alle Sessions des Zielnutzers
  (`delete_for_user`), sodass eine Neuanmeldung nötig ist; ebenso werden
  die Sessions eines gelöschten Nutzers invalidiert (siehe
  [Admin-Endpunkte](#admin-endpunkte-und-startnutzer-seed) und
  Umsetzungsstand).

### CSRF-Schutz (Double-Submit)

Zusätzlich zur Session setzt das Frontend ein zweites Cookie (`calc_csrf`,
nicht `HttpOnly`, `SameSite=Lax`, ebenfalls `Path=/`), das die SPA lesen
kann. Zustandsändernde Browser-Requests (`POST /api/calculate`,
`POST /api/logout` sowie `POST`/`PATCH`/`DELETE` auf `/api/admin/users`)
müssen denselben Wert im Header `X-CSRF-Token` senden;
der Server vergleicht ihn in konstanter Zeit mit dem in der Session
gespeicherten `csrf_secret`. Beide Werte werden bei jedem Login neu erzeugt.
Fehlt die Session, antwortet der Schutz mit `401`; bei gültiger Session und
fehlendem oder falschem CSRF-Token mit `403`. `POST /api/login` ist von
diesem Session-CSRF ausgenommen, weil noch keine Session existiert.

Die OTLP-Pfade `POST /otel/v1/traces`, `/metrics` und `/logs` prüfen
ebenfalls nur die Session, nicht das CSRF-Token (`require_session` ohne
`require_csrf`). Diese Ausnahme ist bewusst: Die Pfade ändern keine
Nutzerdaten und keinen Auth-Zustand, sondern reichen Telemetrie an den
Collector weiter. Mildernd wirken:

- Beide Cookies tragen `SameSite=Lax`; ein Cross-Site-`POST` sendet das
  Session-Cookie daher nicht mit, und ohne Session antwortet der Pfad mit
  `401`.
- Das Frontend akzeptiert nur `application/json` und
  `application/x-protobuf` (`415` sonst) und begrenzt die Body-Größe
  (Standard 256 KiB, `OTEL_MAX_PAYLOAD_BYTES`; `413` bei Überschreitung).
- Das Gateway `webui` erlaubt auf den drei Pfaden nur `POST`, maximal
  256 KiB sowie `30r/s` mit `burst=60 nodelay`; das Token-Minting ist pro
  Nutzer zusätzlich auf 30 Anfragen je 60 s begrenzt (`429` mit
  `Retry-After`).
- Weitergeleitet wird nur mit einem kurzlebigen `aud=otlp-collector`-Token,
  das der Collector per TLS/OIDC prüft.

Details zum OTLP-Pfad stehen in [`security.md`](security.md).

### Token-Aussteller im BFF (RS256/JWKS)

Zwischen den Diensten authentifiziert sich das Frontend nicht über die
Browser-Session, sondern über kurzlebige, RS256-signierte JWTs:

- **Aussteller:** Das Frontend-Prozess erzeugt den Signierschlüssel zur
  Laufzeit (RSA-2048) oder lädt ihn aus einem nicht versionierten lokalen
  PEM. Öffentlich wird nur der öffentliche Schlüssel über `GET /auth/jwks`
  veröffentlicht (Schlüssel-ID `kid` als gekürzter Fingerprint des
  öffentlichen Schlüssels; eine Instanz veröffentlicht genau einen
  Schlüssel). Der Endpunkt ist **intern**: Er ist im Compose-Netz unter
  `http://frontend:8000/auth/jwks` erreichbar; `webui` (nginx) proxyt nur
  `/api/*` und die OTLP-Pfade und reicht `/auth/*` nicht durch
  (`services/webui/nginx.conf`). Nutzer sind ausschließlich die Empfänger
  `backend` und `calcops`, die ihre JWKS-URL über `AUTH_JWKS_URL`
  konfigurieren (Standard `http://frontend:8000/auth/jwks`).
- **Claims:** `iss` (stabiler lokaler Issuer), `sub` (stabile
  Nutzer-Identität, im Code die `users.id` als String), `aud` (genau ein
  Ziel), `typ=at+jwt`, `iat`, `exp` (Lebensdauer standardmäßig 60 s),
  optional `scope` sowie die nicht-autorisierenden Anzeige-Claims `name`
  und `role`.
- **Selbstprüfung der Empfänger:** Backend und calcops prüfen
  Signatur über JWKS, `iss`, `exp`, `aud`, `typ` und gegebenenfalls
  `scope` selbst und schlagen bei fehlender Konfiguration fehl (**fail
  closed**), statt offen zu werden. Das Backend verwendet standardmäßig
  `JwksAuthValidator`; `AUTH_JWKS_URL` konfiguriert die JWKS-URL (Standard
  `http://frontend:8000/auth/jwks`) und `AUTH_ISSUER` den erwarteten Issuer
  (Standard `http://frontend:8000`). Die JWKS wird nicht beim App-Start
  geladen, sondern erst bei der ersten Token-Prüfung. Schlüssel werden nach
  `kid` gecacht; bei unbekanntem `kid` ist höchstens ein Reload innerhalb des
  30-Sekunden-Cooldowns möglich. Ist der Aussteller beim Abruf nicht erreichbar,
  wird das Token abgewiesen.
- **Kein Passthrough:** Ein Token gilt nur für seine eine Audience; ein
  `aud=backend`-Token ist für calcops oder den OTLP-Eingang ungültig. Der
  Aufruf Backend → calcops tauscht das Backend-Subjekt-Token per
  RFC-8693-Token-Exchange am BFF (`POST /auth/token-exchange`) gegen ein
  verengtes calcops-Token (`aud=calcops`, `scope=invoke`); das
  Backend-Token wird nicht durchgereicht.

## Architektur

### Komponenten und Verantwortung

| Komponente | Rolle im Auth-Modell |
|---|---|
| `webui` (nginx) | Statische SPA und Reverse-Proxy; keine Token-Prüfung, keine Session-Kenntnis. Reicht `/api/*` und die OTLP-Pfade `/otel/v1/traces`, `/otel/v1/metrics` und `/otel/v1/logs` an `frontend` weiter; alle anderen `/otel/`-Pfade antworten `404`, und die Token-Endpunkte unter `/auth/*` (samt OIDC-Discovery) werden nicht durchgereicht (`services/webui/nginx.conf`). |
| `frontend` (BFF) | Session-Inhaber und lokaler Token-Aussteller. Prüft Browser-Sessions und CSRF, setzt den Eigentümer aus der Session, stellt JWKS bereit und ruft Backend und OTLP-Eingang mit dienst-internen Tokens auf. |
| `backend` | Prüft Bearer-Tokens mit `aud=backend` selbst, leitet `owner_sub`/`owner_name` aus dem verifizierten Token ab, validiert Eingaben, persistiert und publiziert. |
| `calcops` (`calc-add` usw.) | Reine Rechenfunktion ohne Benutzerkontext. `/compute` verlangt ein Bearer-Token mit `aud=calcops` und Scope `invoke` und prüft es selbst (fail closed). |
| OTLP-Eingang | Das Frontend proxyt den Browser-OTLP-Pfad nur nach gültiger Session und leitet ihn mit einem `aud=otlp-collector`-Token an den Collector weiter. Die Sender (`frontend`/`backend`/`calcops`) holen sich Workload-Tokens per Client-Credentials vom Frontend. Der Collector prüft die Eingänge (gRPC 4317, HTTP 4318) über TLS per OIDC-Authenticator (Issuer Frontend, `aud=otlp-collector`); die Stack-Verifikation ist erfolgt (ohne Bearer `401`, mit gültigem Token `200`). `pg_otel` nutzt die Ausnahme `otlp/pg` (Port 4319, unauthentifiziert, nie am Host veröffentlicht, erreichbar aus `core_net` und – wegen des Scraping-Zugangs – technisch auch aus `edge_net`) und bleibt offen; für die Nginx-Telemetrie gilt analog die Ausnahme `otlp/nginx` (gRPC-Port 4320, unauthentifiziert, nur Traces, nie am Host veröffentlicht), wobei die Nginx-Seite an das Klartext-Relay des Frontends auf 4317 sendet. Das Restrisiko ist in [`security.md`](security.md) und [ADR-012](adr/ADR-012-collector-edge-net-and-otlp-tls.md) dokumentiert (siehe [Restrisiken und offene Punkte](#restrisiken-und-offene-punkte)). |
| `db` (PostgreSQL) | Speichert `users`, `sessions` und `calculations`; die native DB-Auth mit getrennten DB-Rollen bleibt bestehen. |
| `mq` (Redis) | Unverändert; der Stream-Payload enthält keinen Benutzerkontext. Der Eigentümer steht nur im persistierten PostgreSQL-Datensatz. |

Vertrauensgrenzen: Der Browser ist nicht vertrauenswürdig und erhält nie ein
Access-Token. `webui`/nginx ist nur Transport-Proxy, keine
Auth-Entscheidungsstelle. Das Frontend ist die einzige Komponente, die
Browser-Sessions ausstellt und prüft. Backend und calcops vertrauen keiner
Identitätsbehauptung des Frontends, sondern verifizieren das Token selbst.

### Browser-Endpunkte (Spezifikation 5.1)

Alle Browser-Endpunkte liegen unter `/api/` (von `webui` an `frontend`
proxied) und antworten JSON. Zustandsändernde Requests erfordern
`X-CSRF-Token` passend zum CSRF-Cookie.

| Methode/Pfad | Auth | Zweck |
|---|---|---|
| `POST /api/login` | keine (rate-limitiert: 5 Versuche je 60 s, faktisch global pro normalisiertem Benutzernamen, `429` mit `Retry-After`) | Anmeldung; setzt Session- und CSRF-Cookie, liefert `{"user":{"name":"…","role":"…"}}` |
| `POST /api/logout` | Session + CSRF | Beendet die aktuelle Session, löscht beide Cookies (`204`) |
| `GET /api/session` | Session | Aktuelle Identität/Rolle für die UI-Initialisierung |
| `POST /api/calculate` | Session + CSRF | Berechnung wie bisher; Eigentümer aus der Session |
| `GET /api/history` | Session | Letzte Einträge gemäß Rollen-Leseregel |
| `GET /api/results/{id}` | Session | Einzelabruf; `404` bei nicht vorhanden, fremd oder verborgen |
| `GET /api/admin/users` | Session + Admin | Liste aller Nutzer (ohne Passwort-Hashes) |
| `POST /api/admin/users` | Session + Admin + CSRF | Nutzer anlegen (`201`); `409` bei doppeltem Namen, `422` bei ungültigem Body |
| `PATCH /api/admin/users/{id}` | Session + Admin + CSRF | Rolle, Status (`disabled`) und/oder Passwort ändern; `400` gegen Selbst-Aussperrung, `404` bei unbekannter ID, `422` bei ungültigem Body |
| `DELETE /api/admin/users/{id}` | Session + Admin + CSRF | Nutzer löschen (`204`); `400` für das eigene Konto, `404` bei unbekannter ID |
| `GET /api/otlp/token` | Session | *Spezifikation:* kurzlebigen OTLP-Token für direkt sendendes Browser-OTLP — im Code nicht vorhanden, stattdessen proxyt das Frontend (siehe Umsetzungsstand) |
| `GET /api/health` | keine | Readiness/Liveness wie bisher |

### Admin-Endpunkte und Startnutzer-Seed

In Phase 1 ist die eigene `users`-Tabelle die Source of Truth für Konten
und Rollen ([ADR-011](adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md));
die Admin-Verwaltung liegt daher in der App selbst statt in einem
externen IdP. Alle `/api/admin/users`-Endpunkte erfordern eine Session
mit Rolle `admin` (`401` ohne Session, `403` für Nicht-Admin); die
zustandsändernden Requests verlangen zusätzlich das CSRF-Token. POST
antwortet mit `409` bei doppeltem Nutzernamen und mit `422` bei
ungültigem Body, PATCH/DELETE mit `404` bei unbekannter ID;
Selbst-Aussperrung (eigenes Konto per PATCH auf Nicht-Admin setzen,
deaktivieren oder per DELETE löschen) wird mit `400` abgewiesen. Wird
per PATCH Rolle, Status oder Passwort geändert, löscht das Frontend alle
Sessions des Zielnutzers; beim Löschen eines Kontos greift zusätzlich
`ON DELETE CASCADE` von `sessions` auf `users`.

Die Startnutzer (`admin`, `user1`, `user2`) werden beim Start des
Frontend-Service idempotent aus der nicht versionierten lokalen
Konfiguration (`config/local-secrets.conf`, im Frontend als
`SEED_ADMIN_PASSWORD`, `SEED_USER1_PASSWORD` und `SEED_USER2_PASSWORD`)
geseedet: Fehlende Konten werden mit Argon2id-Hash angelegt, vorhandene
Namen bleiben unverändert (`ON CONFLICT DO NOTHING`).

### Dienst-interne Endpunkte (Spezifikation 5.2)

| Aufruf | Auth-Vertrag |
|---|---|
| `frontend` → `backend`, gRPC `SubmitCalculation` (`backend:50051`) | `authorization: Bearer <jwt>` in der gRPC-Metadata, `aud=backend`, `typ=at+jwt`; Identität (`sub`, `name`) reist im Token, der Request erhält kein Client-`owner`-Feld |
| `backend` → `calcops`, `POST /compute` | `Authorization: Bearer <jwt>` mit `aud=calcops`, `scope=invoke`, `typ=at+jwt`; das Token stammt aus dem RFC-8693-Token-Exchange am BFF. Der bestehende JSON-Vertrag (`operand_a`, `operand_b`) bleibt unverändert |
| `backend`/`calcops` → `frontend`, `GET /auth/jwks` | Keine Authentifizierung; nur öffentliche Signaturschlüssel. Konfiguration über `AUTH_JWKS_URL` (Standard `http://frontend:8000/auth/jwks`); nur intern erreichbar, `webui` proxyt den Pfad nicht |
| `frontend` → OTLP-Collector | `Authorization: Bearer <jwt>` mit `aud=otlp-collector`, `typ=at+jwt` |
| Sender (`frontend`/`backend`/`calcops`) → OTLP-Collector | Kurzlebige Workload-Tokens (`aud=otlp-collector`) per Client-Credentials über `POST /auth/workload-token` am Frontend; Konfiguration über `credentials_from_env` (`OTLP_TOKEN_URL`, `OTLP_CLIENT_ID`, `OTLP_CLIENT_SECRET`, CA über `OTLP_CA_CERT_FILE`). Ohne diese Konfiguration baut der Sender einen ungesicherten Kanal ohne Token auf; gegen die TLS+OIDC-Eingänge schlägt der Export fehl |

Token-Fluss für eine Berechnung: Browser (Session-Cookie) → Frontend
(Bearer, `aud=backend`) → Backend → (RFC-8693-Token-Exchange am BFF,
`POST /auth/token-exchange`) → calcops-Token (`aud=calcops`,
`scope=invoke`) → calcops. Sender → Collector: Workload-Token
(`aud=otlp-collector`).

Das OTLP-Client-Secret lässt sich ohne Ausfall rotieren: Während des Übergangs
akzeptiert das Frontend neben `OTLP_CLIENT_SECRET` zusätzlich den vorherigen
Wert aus `OTLP_CLIENT_SECRET_PREVIOUS`. Der Ablauf steht unter
[Observability](observability.md#otlp-client-secret-rotieren).

### Datenmodell

Die Tabellen entstehen über die Migrationen unter
`services/db/migrations/`:

- **`users`** (Migration 002): `id` (BIGSERIAL), `username` (eindeutig),
  `password_hash` (Argon2id, kein Klartext), `role` (`admin` oder `user`,
  per CHECK), `created_at`, `disabled`. Deaktivierte Nutzer können sich
  nicht anmelden. Die Startnutzer (`admin`, `user1`, `user2`) legt ein
  idempotenter Seed beim Frontend-Start aus der lokalen Konfiguration an
  (siehe [Admin-Endpunkte und Startnutzer-Seed](#admin-endpunkte-und-startnutzer-seed)).
- **`sessions`** (Migration 002): `id_hash` (Primärschlüssel, nur der Hash
  der Session-ID), `user_id` (Fremdschlüssel auf `users` mit
  `ON DELETE CASCADE`), `created_at`, `expires_at` (absolute Grenze),
  `csrf_secret`, `last_seen` (Inaktivitätsprüfung). Indizes auf `user_id`
  und `expires_at`; das Aufräumen abgelaufener Sessions erfolgt best-effort
  beim Zugriff.
- **`calculations`-Erweiterung** (Migrationen 001 und 003): `owner_sub`
  (autoritativer Eigentümer, maßgeblich für Berechtigungen), `owner_name`
  (reine Anzeige) und `status` (per CHECK erlaubt: `done`, `error`,
  `timeout`; geschrieben wird derzeit nur `done`, `error` und `timeout` sind
  reserviert), danach als `NOT NULL` erzwungen. Index auf
  `(owner_sub, created_at DESC, id DESC)` für die Historien-Abfragen.
  Altzeilen ohne Eigentümer tragen aus den Migrationen den historischen
  Platzhalter `owner_sub='admin'`; er bezeichnet keinen realen Nutzer,
  sondern nur die vor der Multi-User-Umstellung herrenlosen Einträge.
  `owner_sub` hat bewusst **keinen** Fremdschlüssel auf `users.id`: Die
  Spalte ist TEXT (die Nutzer-ID als String) und enthält die genannten
  `admin`-Altzeilen, ein FK wäre also nicht ohne Datenänderung setzbar.
  Außerdem soll die Historie eine Kontolöschung überleben
  (Nachvollziehbarkeit): `DELETE /api/admin/users/{id}` entfernt Konto und
  Sessions, nicht die `calculations`-Zeilen; die Admin-Ansicht zeigt sie
  weiterhin. `users.id` ist BIGSERIAL, dessen Sequenz beim Löschen nicht
  zurückgesetzt wird; eine Wiederverwendung alter IDs wäre nur nach
  manuellem Sequenz-Reset möglich.

### Fehlersemantik 401/403/404

- **401 Unauthorized:** fehlende, abgelaufene oder ungültige Session bzw.
  fehlendes/ungültiges Token. Browser-Antworten tragen
  `WWW-Authenticate: Session`; das Backend meldet Token-Fehler über den
  gRPC-Status `UNAUTHENTICATED` mit deutschsprachiger Detailmeldung. Der
  Körper ist ein einheitliches deutschsprachiges Fehlerobjekt ohne interne
  Details.
- **403 Forbidden:** nur bei **gültiger** Identität ohne Berechtigung, etwa
  falsches CSRF-Token bei gültiger Session, eine Rolle, die der Dienst
  nicht zulässt, oder ein Nicht-Admin auf `/api/admin/users`. Für
  fremde Einzelabrufe wird bewusst **nicht** 403, sondern 404 geliefert.
- **400/409/422 (Admin-Endpunkte):** `400` gegen Selbst-Aussperrung
  (eigenes Konto sperren, degradieren oder löschen), `409` bei doppeltem
  Nutzernamen beim Anlegen und `422` bei ungültigem Body.
- **404 Not Found:** Ressource existiert nicht **oder** darf nicht
  offengelegt werden (fremde bzw. verborgene Einträge). Text und Struktur
  sind in beiden Fällen identisch.
- **429 Too Many Requests:** Rate-Limit erreicht, mit `Retry-After`
  (beispielsweise beim OTLP-Minting). **5xx**-Antworten leaken keine
  Auth-Details; fehlt die Auth-Konfiguration, schlagen geschützte Endpunkte
  fehl statt offen zu werden.

### Fehlerhüllen der Auth-Schnittstellen

| Schnittstelle | Fehlerhülle | Konvention |
|---|---|---|
| Browser-Web-API (`/api/*`) | `{"detail": "<Text>"}`; Request-Validierung `422 {"detail": [{"loc", "msg", "type"}, ...]}` | FastAPI-Standard; `401` mit `WWW-Authenticate: Session`, `429` und der `503` bei Backend-Überlast mit `Retry-After`. |
| Token-Endpunkte (`/auth/workload-token`, `/auth/token-exchange`) | `{"error": "<code>", "error_description": "<deutsch>"}` (RFC 6749 §5.2); Erfolg ist die OAuth-Token-Antwort | `error_description` ist optional; auch Fehler tragen `Cache-Control: no-store` und `Pragma: no-cache`; `401 invalid_client` am Workload-Endpunkt trägt `WWW-Authenticate: Bearer`. |

Die Fehlerhüllen der internen Dienst-Schnittstellen (CalcOps REST, Backend gRPC,
OTLP-Proxy) stehen in [Architektur](architecture.md).

## Bedrohungsmodell

### Schutzgüter (Assets)

| Asset | Schutzziel |
|---|---|
| Passwörter | Vertraulichkeit; nur als Argon2id-Hash speichern, nie im Klartext in DB, Logs oder Fehlermeldungen |
| Session-IDs und CSRF-Secrets | Vertraulichkeit; die rohe Session-ID nur im `HttpOnly`-Cookie, in der DB nur ihr Hash |
| Dienst-Bearer-Tokens | Vertraulichkeit und Einmaligkeit je Empfänger; kurzlebig, nie im Browser |
| Signierschlüssel des Token-Ausstellers | Vertraulichkeit; nie ins Repository, öffentliche Schlüssel nur über JWKS |
| Historie (Berechnungen je Nutzer) | Vertraulichkeit je Eigentümer; keine Existenz-Offenbarung fremder Einträge |

### Angreifer

- **Bösartiger oder kompromittierter Browser-Client:** versucht, fremde
  Historie zu lesen, fremde Berechnungen unter fremdem Namen einzureichen
  oder ohne Session zu rechnen.
- **Netz-Angreifer innerhalb des Stacks:** erreicht `core_net`-Dienste
  direkt (etwa `calcops` oder den Collector) und versucht, sie ohne Token
  oder unter fremder Identität aufzurufen.
- **Diebstahl von Cookies oder Tokens:** gestohlene Session-Cookies oder
  Bearer-Tokens werden wiederverwendet, solange sie gültig sind.

### Gegenmaßnahmen je Bedrohung

| Bedrohung | Gegenmaßnahme |
|---|---|
| XSS im Browser liest Tokens aus | Session-Cookie ist `HttpOnly`; Access-Tokens erscheinen nicht in JavaScript, `localStorage`/`sessionStorage` oder URLs. Skript aus fremdem Kontext kommt an die Session-ID nicht heran. |
| CSRF: angesteuerte zustandsändernde Requests mit fremdem Cookie | `SameSite=Lax` auf beiden Cookies plus Double-Submit: `X-CSRF-Token`-Header wird mit dem serverseitigen Session-Secret verglichen; beide Werte entstehen bei jedem Login neu. |
| Session-Diebstahl / DB-Leak von Sessions | In der DB steht nur der SHA-256-Hash der Session-ID; absolute Lebensdauer (12 h) und Inaktivitätsgrenze (30 min) werden serverseitig erzwungen; Logout sowie Rollenwechsel, Deaktivierung und Passwortänderung über die Admin-Endpunkte invalidieren serverseitig. |
| Missbrauch gestohlener oder fremder Dienst-Tokens | RS256-Signatur über JWKS, Prüfung von `iss`, `exp`, `aud`, `typ=at+jwt` durch jeden Empfänger selbst, kurze TTL (60 s), genau eine Audience je Token; calcops verlangt zusätzlich `scope=invoke`. Kein Token für einen Empfänger gilt bei einem anderen. |
| Passwort-Diebstahl (DB-Leak) | Argon2id-Hash mit OWASP-Richtwert (`time_cost=3`, `memory_cost=65536` KiB, `parallelism=4`), zufälliges Salt je Passwort; Klartext verlässt die Hashfunktion nie. |
| Leaks über Logs und Fehlermeldungen | Logs enthalten keine Passwörter, Session-IDs, Bearer-Tokens, CSRF-Secrets oder Signierschlüssel; erlaubt sind pseudonyme Felder (`user_id`/`owner_sub`, Rolle, Request-ID, Ergebniscode). Fehlermeldungen sind deutsch, knapp und einheitlich (`401` beim Login, `404` beim Einzelabruf). Das OTLP-Minting ist pro Nutzer rate-limitiert (30 Anfragen je 60-s-Fenster, `429` mit `Retry-After`); für `/api/` greift zusätzlich das allgemeine Gateway-Limit aus [`security.md`](security.md). |
| Existenzprobe über Fehlercodes | Fremde, verborgene und nicht vorhandene Einträge antworten identisch mit `404`; Login-Fehler sind unabhängig von der Ursache einheitlich. |

### Restrisiken und offene Punkte

- **Direktaufruf im `core_net`:** calcops verlangt ein Bearer-Token mit
  `aud=calcops` und Scope `invoke`; ohne gültiges Token antwortet
  `/compute` mit `401`, bei unzureichendem Scope mit `403`. Ein Akteur mit
  Netz-Zugang im `core_net` kann den Dienst damit nicht mehr ohne Token
  aufrufen. Der Collector prüft die OTLP-Eingänge per OIDC-Authenticator; die
  DB-Telemetrie über `pg_otel` (OTLP/HTTP) bleibt eine offene Ausnahme:
  Belegt ist nur die GUC `otel.otlp_headers` (nur Superuser) für statische
  Header, ohne Token-Refresh/OIDC-Client-Flow. Die Collector-Prüfung wird
  dafür nicht global abgeschaltet; die Stack-Verifikation der Eingänge
  4317/4318 ist erfolgt (ohne Bearer `401`, mit gültigem Token `200`, TLS).
  Für Nginx-Traces gilt analog die unauthentifizierte Ausnahme `otlp/nginx`
  auf Port 4320 (nur Traces, nie am Host veröffentlicht), erreichbar über das
  Klartext-Relay des Frontends auf 4317.
- **Kein TLS-Zwang lokal:** Ohne TLS fehlt das `Secure`-Attribut am Cookie;
  ein Netz-Angreifer außerhalb des Stacks könnte Session-Cookies im
  Klartext abfangen. Für gehärteten Betrieb ist eine TLS-Terminierung
  vorzusehen.
- **Replay innerhalb der TTL:** Ein gestohlenes kurzlebiges Token ist bis
  zu seiner Ablaufzeit (60 s) gültig; es gibt keine Replay-Sperre (etwa
  per `jti`). Die kurze Lebensdauer begrenzt das Fenster.
- **Login-Rate-Limit, aber keine Kontosperre:** `POST /api/login` ist in der
  Anwendung rate-limitiert: 5 Versuche je 60 s pro normalisiertem
  Benutzernamen, danach `429` mit `Retry-After`; nach einem erfolgreichen
  Login wird der Zähler zurückgesetzt. Das Limit wirkt faktisch global pro
  Benutzername (kontobasiert): Der Nginx-Proxy reicht keine Client-Adresse
  weiter, `request.client.host` ist daher für alle Anfragen die Adresse des
  Nginx-Containers. Ein Angreifer kann ein Konto so durch fremde Fehlversuche
  gezielt sperren. Zusätzlich greift das allgemeine Gateway-Limit für `/api/`
  aus [`security.md`](security.md). Eine Kontosperre oder ein exponentieller
  Backoff auf Kontoebene ist offen.
- **Schlüsselrotation:** Eine Instanz veröffentlicht genau einen Schlüssel;
  Rotation mit mehreren aktiven `kid`s ist vorgesehen, in Phase 1 aber
  manuell über die Laufzeit-Erzeugung bzw. ein geladenes PEM.
- **Kein MFA, keine Selbstregistrierung, kein Passwort-Reset:** Phase-1
  bewusste Negativ-Abgrenzung; Passwortsicherheit hängt an der
  Argon2id-Härtung und an der Geheimhaltung von `config/local-secrets.conf`.

## Umsetzungsstand

### Umgesetzt

- **Login, Session, Logout und CSRF:** `POST /api/login` (einheitliche
  `401`-Meldung bei unbekanntem, deaktiviertem Nutzer oder falschem
  Passwort), `GET /api/session` und `POST /api/logout` (beendet die
  aktuelle Session, löscht beide Cookies). Session-Store in PostgreSQL mit
  Hash-only-Speicherung, absoluter Grenze, Inaktivitätsgrenze und
  CSRF-Prüfung gegen das serverseitige Secret.
- **Passwort-Hashing:** Argon2id über `argon2-cffi` mit den Parametern aus
  dem Bedrohungsmodell; Verifikation liefert für leere/fremde Hashformate
  `False` statt einer Ausnahme.
- **Token-Aussteller und JWKS:** Das Frontend stellt RS256-Tokens mit
  `typ=at+jwt` und je einer Audience aus (`aud=backend`,
  `aud=otlp-collector`, `aud=calcops` über den Token-Exchange; `scope` wird
  unterstützt) und veröffentlicht die öffentliche JWKS unter `GET /auth/jwks`
  (intern; `webui` proxyt den Pfad nicht).
- **Backend-Bearer-Prüfung:** Der gRPC-Service
  `calculator.CalculatorService/SubmitCalculation` (Port `50051`) verlangt ein
  `aud=backend`-Token in der Metadata `authorization`, prüft Signatur/Claims
  selbst (JWKS-Abruf mit Reload-Cooldown bei unbekanntem `kid`, fail closed),
  verlangt eine Rolle `admin` oder `user` und leitet `owner_sub`/`owner_name`
  aus dem verifizierten Token ab. `create_backend_app` verwendet dafür
  standardmäßig `JwksAuthValidator`; der JWKS-Abruf erfolgt nicht beim
  Lifespan-Start, sondern erst bei der ersten Token-Prüfung. `AUTH_JWKS_URL`
  (Standard `http://frontend:8000/auth/jwks`) und `AUTH_ISSUER` (Standard
  `http://frontend:8000`) konfigurieren Endpunkt und erwarteten Issuer. Fehler
  werden als gRPC-Status `UNAUTHENTICATED` bzw. `PERMISSION_DENIED` gemeldet.
- **Browser-API-Schutz:** `POST /api/calculate` erfordert Session + CSRF,
  lehnt unbekannte/deaktivierte Nutzer ab und mintet ein
  `aud=backend`-Token für den gRPC-Aufruf. `GET /api/history` liefert die
  rollenbasierte Historie (user: 10 eigene; admin: Union, max. 30).
  `GET /api/results/{id}` liefert nur sichtbare Einträge und sonst
  einheitlich `404`.
- **Admin-Verwaltung und Startnutzer-Seed:** `GET`/`POST`/`PATCH`/`DELETE`
  auf `/api/admin/users` (nur Admin-Session, zustandsändernd mit CSRF)
  legen Nutzer an, ändern Rolle, Status und Passwort und löschen Konten;
  Rollenwechsel, Deaktivierung und Passwortänderung löschen alle Sessions
  des Zielnutzers. Die Startnutzer (`admin`, `user1`, `user2`) werden beim
  Frontend-Start idempotent aus der lokalen Konfiguration geseedet;
  vorhandene Konten bleiben unverändert (siehe
  [Admin-Endpunkte und Startnutzer-Seed](#admin-endpunkte-und-startnutzer-seed)).
- **OTLP-Browser-Pfad:** `POST /otel/v1/traces`, `/metrics` und `/logs`
  erfordern eine gültige Session; das Frontend mintet je Weiterleitung ein
  `aud=otlp-collector`-Token und begrenzt das Minting pro Nutzer
  (30/60 s, `429` mit `Retry-After`). Der Endpunkt `GET /api/otlp/token`
  aus der Spezifikation ist dafür nicht vorhanden; der Proxy-Pfad ist die
  gewählte Variante bei gleichem Token-Vertrag.
- **Collector-OIDC-Prüfung:** Die OTLP-Eingänge (gRPC 4317, HTTP 4318) sind
  per TLS und OIDC-Authenticator geschützt (Issuer Frontend,
  `aud=otlp-collector`, JWKS über
  `GET /.well-known/openid-configuration`). Die Stack-Verifikation ist
  erfolgt: ohne Bearer `401`, mit gültigem Token `200`, TLS end-to-end
  belegt.
- **calcops-Prüfung und Token-Exchange:** `POST /compute` verlangt
  `aud=calcops` mit Scope `invoke` und prüft das Token selbst (fail
  closed; `401` ohne gültiges Token, `403` bei unzureichendem Scope). Der
  Worker tauscht das geprüfte Backend-Subjekt-Token per RFC-8693 am BFF
  (`POST /auth/token-exchange`) gegen ein verengtes calcops-Token; kein
  Passthrough des Backend-Tokens.
- **Tests:** Unit-, Integrations-, Playwright-E2E- und Negativtests gemäß
  der Teststrategie der Spezifikation (Abschnitt 9) sind vorhanden
  (`tests/unit/`, `tests/integration/`, `tests/e2e/`; TASK-27.10,
  TASK-27.10.1 und TASK-27.10.2 sind abgeschlossen).

### Geplant / offen

- **`pg_otel`-Ausnahme:** Die DB-Telemetrie sendet an den Receiver
  `otlp/pg` (Port 4319, unauthentifiziert, nie am Host veröffentlicht,
  erreichbar aus `core_net` und – wegen des Scraping-Zugangs – technisch
  auch aus `edge_net`), weil `pg_otel` keine kurzlebigen OIDC-Tokens
  erneuern kann. Das Restrisiko ist in
  [`security.md`](security.md) und
  [ADR-012](adr/ADR-012-collector-edge-net-and-otlp-tls.md) dokumentiert.
  Belegt sind nur statische Header per `otel.otlp_headers` (Superuser),
  ohne Token-Refresh/OIDC-Client-Flow; die Prüfung der Eingänge
  4317/4318 bleibt davon unberührt. Details in
  [Observability](observability.md).

### Nachweise (historisch)

Die folgenden Nachweisdateien unter [`nachweise/`](nachweise/) stammen aus
einem Lauf vom 2026-12-16 (Git-HEAD `97bc9ad`) und belegen den Stand genau
dieses Laufs, nicht den aktuellen Stand:

- [`nachweise/auth-unit-tests.txt`](nachweise/auth-unit-tests.txt) (`470 passed`)
- [`nachweise/auth-integration-test.txt`](nachweise/auth-integration-test.txt) (`11 passed`)
- [`nachweise/auth-ruff.txt`](nachweise/auth-ruff.txt) (`All checks passed!`)
- [`nachweise/auth-pyright.txt`](nachweise/auth-pyright.txt) (`0 errors, 0 warnings, 0 informations`)

Der Testbestand ist seither gewachsen (zuletzt 588 Unit-Tests); für die
Abnahme zählt der aktuelle `main`-Stand, nicht diese Dateien.

## Quellen

- [Design-Spezifikation Auth (2026-12-15)](superpowers/specs/2026-12-15-auth-multiuser-design.md)
- [PDR-001: Authentifizierung, Rollen und per-User-Historie](pdr/PDR-001-auth-rollen-und-per-user-historie.md)
- [ADR-009: Lokale Session-Auth im BFF plus lokaler RS256-Token-Aussteller](adr/ADR-009-lokale-session-auth-und-token-aussteller.md)
- [ADR-010: Session-Store in PostgreSQL](adr/ADR-010-session-store-postgresql.md)
- [ADR-011: Eigene `users`-Tabelle und Admin-Verwaltung](adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md)
- [`security.md`](security.md) — allgemeine Sicherheitsregeln des Stacks
