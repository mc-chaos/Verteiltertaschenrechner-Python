# Design-Spezifikation: Authentifizierung, Rollen und per-User-Historie

- **Datum:** 2026-12-15
- **Status:** Umgesetzt (Phase 1, akzeptiert)
- **Hinweis (2026-12-21):** Der SOAP-Aufruf zwischen `frontend` und `backend` ist
  durch [ADR-013](../../adr/ADR-013-grpc-statt-soap.md) abgelöst (gRPC); die
  Auth-Regeln gelten für den gRPC-Aufruf entsprechend.
- **Geltungsbereich:** Ergänzung der bestehenden Spezifikation `2026-12-06-verteilter-taschenrechner-design.md` und `2026-12-09-calcops-design.md`.
- **Referenzen (Schwesterprojekte, nur gelesen):** `Verteilter-Taschenrechner-rust/docs/` (`design-auth.md`, `fine-concept-auth.md`, `pdr-0002-auth-rollen-und-per-user-historie.md`, `adr-0002-auth-idp-tls.md`, `SPECS.md` §15, `security.md`, `threat-model.md`) sowie `Verteilter-Taschenrechner-Java/docs/` (SPECS.md, ADR-001..009, PDR-README, `nachweise/`). Die dort beschriebenen Auth-Muster (Rauthy/OIDC, BFF-Session, Rollen `admin`/`user`, `owner_sub`/`owner_name`/`status`, Token-Exchange, OTLP-Audience) sind die Vorlage; die bewussten Abweichungen stehen in Abschnitt 11.

---

## 1. Ziel und Umfang

Diese Spezifikation beschreibt den Übergang vom anonymen Betrieb zu einem Multi-User-Betrieb mit Authentifizierung und Autorisierung (AuthN/AuthZ) für dieses Projekt.

**Im Umfang (Phase 1):**

- Anmeldung und Abmeldung über die WebUI (Frontend als BFF), serverseitige Session.
- Zwei Rollen: `admin` und `user`. Rollen und Konten werden lokal in PostgreSQL geführt.
- Historie ist je Nutzer getrennt; der Eigentümer wird serverseitig aus der geprüften Identität ermittelt.
- Absicherung der Browser-Endpunkte (`/api/*`), des internen SOAP-Aufrufs Frontend → Backend, der calcops-Aufrufe Backend → calcops und des OTLP-Eingangs.
- Das Frontend ist zugleich lokaler Token-Aussteller (RS256, JWKS unter eigenem Pfad) für dienst-interne Bearer-Tokens mit eigener Audience je Empfänger.
- Erweiterung des Datenmodells `calculations` um `owner_sub`, `owner_name`, `status` sowie neue Tabellen `users` und `sessions`.
- Health-Endpunkte bleiben ohne Authentifizierung erreichbar.

**Nicht im Umfang (Phase 1):** externer Identity Provider, SSO, OAuth/OIDC-Login-Flow, mTLS zwischen Diensten, TLS-Zwang in der lokalen Entwicklung, Self-Service-Registrierung, Passwort-Reset per E-Mail, Mehr-Faktor-Authentifizierung.

## 2. Abgrenzung

- **Kein externer IdP in Phase 1.** Im Gegensatz zu den Schwesterprojekten (Rust/Java: Rauthy als OIDC-IdP im Compose-Setup) verwendet dieses kleine lokale Python-Projekt in Phase 1 eine lokale Session-Authentifizierung im BFF mit lokalem Benutzer-Store in PostgreSQL. Begründung: geringere Betriebs- und Konfigurationslast, keine zusätzliche `0.x`-IdP-Abhängigkeit, kein Seeding/Client-Management, passend zur lokalen Lern- und Referenzumgebung.
- **Kein SSO, kein OAuth/OIDC.** Es gibt keinen Authorization-Code-Flow, keinen PKCE-Redirect und keine externen Token-Claims.
- **OIDC/Rauthy als dokumentierte spätere Erweiterung.** Der dienst-interne Token-Vertrag (Abschnitt 4/5) ist so geschnitten, dass ein späterer Wechsel auf einen externen OIDC-Issuer (z. B. Rauthy wie in den Schwesterprojekten) die Backend/calcops/OTLP-Prüflogik nicht grundsätzlich neu erfindet: geprüft werden weiterhin `iss`, `exp`, `aud`, `typ` und die Signatur über JWKS. Die Entscheidung und der Migrationspfad sind in [ADR-009](../../adr/ADR-009-lokale-session-auth-und-token-aussteller.md) festgehalten.

## 3. User Stories

- **US-1 Anmeldung/Abmeldung:** Als Nutzer kann ich mich mit Benutzername und Passwort anmelden und mich wieder abmelden. Nach dem Login habe ich eine aktive Session; nach dem Logout ist die Session ungültig.
- **US-2 Zugriffsschutz:** Als nicht angemeldeter Nutzer erhalte ich bei Rechen- und Historie-Anfragen `401 Unauthorized` (mit `WWW-Authenticate`); ohne gültige Session kann ich weder rechnen noch Historie abrufen.
- **US-3 Eigene Historie (user):** Als Nutzer mit Rolle `user` sehe ich die neuesten 10 eigenen Berechnungseinträge, neueste zuerst.
- **US-4 Admin-Historie:** Als Nutzer mit Rolle `admin` sehe ich die Union der neuesten 10 Einträge je Nutzer, insgesamt höchstens 30 Zeilen (nur Anzeige, nicht Retention).
- **US-5 Einzelabruf ohne Offenbarung:** Als Nutzer kann ich nur eigene Einträge lesen. Beim Einzelabruf eines fremden Eintrags (`GET /api/results/{id}`) antwortet das System einheitlich mit `404 Not Found`, ohne die Existenz des Eintrags offenzulegen. Fremde `done`/`error`-Einträge sind nur für `admin` lesbar; fremde `timeout`-Einträge sind auch für `admin` nicht lesbar.
- **US-6 Rollenwechsel erzwingt Neuanmeldung:** Wenn die Rolle eines Nutzers geändert wird, werden seine aktiven Sessions zerstört; der Nutzer muss sich neu anmelden, bevor neue Rechte gelten.
- **US-7 Nutzerverwaltung:** Als `admin` kann ich Nutzer anlegen und deaktivieren. Deaktivierte Nutzer können sich nicht neu anmelden; bestehende Sessions werden bei Deaktivierung zerstört.

## 4. Architektur

### 4.1 Rollen der Komponenten

| Komponente | Rolle im Auth-Modell |
|---|---|
| `webui` (nginx) | Statisches Ausliefern der SPA und Reverse-Proxy wie bisher; keine Token-Prüfung, keine Session-Kenntnis. Reicht `/api/*` und `/otel/*` an `frontend` weiter. |
| `frontend` (BFF) | **Session-Inhaber und lokaler Token-Aussteller.** Authentifiziert Browser-Requests über Session-Cookie, erzwingt CSRF, setzt `owner` aus der Session, tauscht den Browser-Kontext gegen kurzlebige dienst-interne Bearer-Tokens aus und ruft Backend/calcops/OTLP mit diesen Tokens auf. Stellt JWKS bereit. |
| `backend` | Prüft dienst-interne Bearer-Tokens (`aud=backend`) selbst. Setzt `owner_sub`/`owner_name` serverseitig aus dem verifizierten Token. Validiert Eingaben wie bisher, persistiert und publiziert. |
| `calcops` | Prüft dienst-interne Bearer-Tokens (`aud=calcops`, Scope `invoke`) selbst. Reine Rechenfunktion ohne Benutzerkontext; Token-Prüfung schützt vor unbefugtem Direktaufruf im `core_net`. |
| `otel-collector` / OTLP-Eingang | Der Browser-OTLP-Pfad wird über `frontend` gemintet/weitergereicht: `frontend` gibt nur nach gültiger Session einen kurzlebigen OTLP-Token (`aud=otlp-collector`) aus bzw. prüft ihn am Gateway. Collector-seitige OIDC-Prüfung ist die spätere OIDC-Ausbaustufe (Abschnitt 2/11). |
| `db` (PostgreSQL) | Speichert `users`, `sessions`, `calculations`. Native DB-Auth bleibt bestehen (getrennte DB-Rollen). |
| `mq` (Redis) | Unverändert; kein Benutzerkontext im Stream-Payload außer dem bereits serverseitig gesetzten Eigentümer im Berechnungsdatensatz. |

### 4.2 Vertrauensgrenzen

- Der Browser ist **nicht vertrauenswürdig**. Er erhält nie ein Access-Token; Access-Tokens erscheinen nicht in JavaScript, nicht in `localStorage`/`sessionStorage` und nicht in URLs.
- `webui`/nginx ist Transport-Proxy, keine Auth-Entscheidungsstelle.
- Das `frontend` ist die einzige Komponente, die Browser-Sessions ausstellt und prüft.
- `backend` und `calcops` vertrauen **nicht** dem Frontend als Identitätsbehauptung, sondern verifizieren das dienst-interne Bearer-Token selbst (Signatur über JWKS, `iss`, `exp`, `aud`, `typ`). Der Eigentümer (`owner_sub`) wird aus dem verifizierten Token gelesen, nie aus einem Client-Feld.
- Dienst-interne Tokens sind kurzlebig und audience-gebunden; ein Token für `backend` ist für `calcops` oder `otlp-collector` ungültig.

### 4.3 Session und lokaler Token-Aussteller

- **Session:** serverseitig in PostgreSQL (`sessions`). Der Browser hält nur eine opake, zufällige Session-ID als Cookie. Das Cookie ist `HttpOnly`, `SameSite=Lax`, `Path=/`; das Attribut `Secure` wird nur gesetzt, wenn die Anfrage über TLS ankommt (in lokaler Entwicklung ohne TLS daher kein `Secure`-Attribut, siehe Abschnitt 11). Die Session hat eine absolute Lebensdauer (z. B. 12 h) und eine Inaktivitätsgrenze (z. B. 30 min); beide werden serverseitig erzwungen.
- **CSRF:** Double-Submit-Token. Das Frontend setzt zusätzlich ein nicht-`HttpOnly`-CSRF-Cookie (lesbar für die SPA, `SameSite=Lax`) und erwartet denselben Wert im Header `X-CSRF-Token` bei allen zustandsändernden Browser-Requests (`POST /api/login` ausgenommen vom Session-CSRF, aber rate-limitiert; `POST /api/logout`, `POST /api/calculate` erfordern gültige Session + CSRF). Beide Werte werden bei Login neu erzeugt.
- **Lokaler Token-Aussteller (im Frontend-Prozess):** erzeugt RS256-signierte JWTs. Der private Schlüssel wird zur Laufzeit erzeugt oder aus einer nicht versionierten lokalen Datei unter `config/` geladen (nie ins Repo); der öffentliche Schlüssel wird über `GET /auth/jwks` (JWKS, `kid`-Rotation-fähig) bereitgestellt. Tokens enthalten mindestens `iss` (stabiler lokaler Issuer, z. B. `http://frontend:8000` im Compose-Netz), `sub` (`owner_sub`), `exp`, `iat`, `aud` (genau ein Ziel), `scope` (bei calcops `invoke`), `typ=at+jwt` sowie nicht-autorisierende Anzeige-Claims (`name`, `role`) nur wo nötig. Lebensdauer kurz (z. B. 60 s), keine Refresh-Tokens für Dienst-Tokens.
- **Token-Fluss:** Browser → (Session-Cookie) → Frontend → (Bearer `aud=backend`) → Backend → (Bearer `aud=calcops`, scope `invoke`) → calcops. Für OTLP: Browser → (Session-Cookie) → Frontend `POST/GET /api/otlp/token` → kurzlebiger Token `aud=otlp-collector` (oder Frontend proxyt OTLP nach Prüfung). In Phase 1 proxyt Frontend den Browser-OTLP-Pfad und reicht nur mit gültiger Session weiter; die Ausstellung eines separaten Browser-OTLP-Tokens ist optional, der Prüfvertrag (`aud=otlp-collector`, `typ=at+jwt`) ist identisch.

## 5. API-Vertrag

### 5.1 Browser-Endpunkte (BFF, Session-basiert)

Alle Browser-Endpunkte liegen unter `/api/` (durch `webui` an `frontend` proxied). Antworten sind JSON (`application/json; charset=utf-8`), sofern nicht anders angegeben. Zustandsändernde Requests erfordern `X-CSRF-Token` passend zum CSRF-Cookie.

| Methode/Pfad | Auth | Zweck | Erfolg | Fehler |
|---|---|---|---|---|
| `POST /api/login` | nein (rate-limitiert) | Anmeldung mit `{"username":"…","password":"…"}` | `200` mit Session-Cookie + CSRF-Cookie + Body `{"user":{"name":"…","role":"admin\|user"}}` | `422` ungültiger Body (Schema-Validierung), `401` falsche Credentials (einheitliche Meldung, kein Hinweis ob Nutzer existiert), `429` Rate-Limit |
| `POST /api/logout` | Session + CSRF | Beendet die aktuelle Session und löscht beide Cookies | `204` (Cookies gelöscht/ungültig) | `401` ohne gültige Session |
| `GET /api/session` | Session | Aktuelle Identität/Rolle liefern (für UI-Initialisierung) | `200` `{"user":{"name":"…","role":"…"}}` | `401` |
| `POST /api/calculate` | Session + CSRF | Berechnung wie bisher, Eigentümer aus Session | `200` Ergebnis (bestehender Vertrag, erweitert um `owner_name`/`status` nur intern; öffentlicher Response bleibt kompatibel, `calculation_id`/Operanden/Resultat/`created_at`) | `400`/`422` Validierung, `401`, `429` Rate-Limit, `502`/`504` wie bisher |
| `GET /api/history` | Session | Letzte Einträge gemäß Rollen-Leseregel (Abschnitt 3/6) | `200` `{"items":[...]}` | `401` |
| `GET /api/results/{id}` | Session | Einzelabruf eines Eintrags | `200` Eintrag | `401`, `404` bei nicht vorhanden / fremd / fremder `timeout` (einheitliche Antwort) |
| `GET /api/otlp/token` | Session | Kurzlebigen OTLP-Token für Browser-Telemetrie liefern (nur wenn Browser direkt OTLP senden soll) | `200` `{"access_token":"…","token_type":"Bearer","expires_in":60}` | `401`, `429` Rate-Limit |
| `GET /api/health` | nein | Readiness/Liveness wie bisher | `200` | `503` |
| `GET /auth/jwks` | nein (intern/public key only) | JWKS des lokalen Ausstellers (öffentliche Schlüssel) | `200` JWK-Set | `500` nur bei Fehlkonfiguration |

**Hinweise:**
- `POST /otel/v1/traces` (bestehender Browser-OTLP-Pfad) bleibt am `webui`/`frontend` bestehen. In Phase 1 akzeptiert das Frontend OTLP nur bei gültiger Session (Cookie) und leitet es mit dienst-internem `aud=otlp-collector`-Token an den Collector weiter; alternativ kann die SPA über `/api/otlp/token` einen Token holen. Die gewählte Variante wird in der Umsetzung festgelegt, der Prüfvertrag bleibt gleich.
- Es gibt **kein** Browser-Access-Token für API-Aufrufe; die SPA authentifiziert sich ausschließlich über das Session-Cookie.

### 5.2 Dienst-interne Endpunkte

| Aufruf | Auth | Vertrag |
|---|---|---|
| `frontend` → `backend` SOAP `POST /ws/calculator` | `Authorization: Bearer <jwt>`, `aud=backend`, `typ=at+jwt` | Bestehender SOAP-1.1-Vertrag (`SubmitCalculationRequest/Response/Fault`). Zusätzlich trägt der Request die serverseitig gesetzte Identität im JWT (`sub`, `name`); der SOAP-Body wird **nicht** um ein Client-`owner`-Feld erweitert. |
| `backend` → `calcops` `POST /compute` | `Authorization: Bearer <jwt>`, `aud=calcops`, `scope=invoke`, `typ=at+jwt` | Bestehender JSON-Vertrag (`operand_a`, `operand_b` → `result`/Fehler) unverändert. |
| `frontend` → OTLP Collector | `Authorization: Bearer <jwt>`, `aud=otlp-collector`, `typ=at+jwt` | OTLP/HTTP wie bisher. |

### 5.3 Fehlersemantik

- **401 Unauthorized:** fehlende, abgelaufene oder ungültige Session/Token. Antwort enthält `WWW-Authenticate: Bearer realm="verteilter-taschenrechner", error="invalid_token"` (bei Token-Prüfung) bzw. `WWW-Authenticate: Session` (bei Browser-Session ohne Redirect). Körper: einheitliches JSON-Fehlerobjekt ohne interne Details.
- **403 Forbidden:** nur bei **gültiger** Identität, der die Berechtigung fehlt (z. B. nicht-`admin` auf Admin-Verwaltungsaktion). Für fremden Einzelabruf wird bewusst **nicht** 403, sondern 404 geliefert (keine Existenz-Offenbarung).
- **404 Not Found:** Ressource existiert nicht **oder** darf nicht offengelegt werden (Einzelabruf fremder/verborgener Einträge). Antworttext und -struktur sind in beiden Fällen identisch.
- **429 Too Many Requests:** Rate-Limit erreicht (Login, OTLP-Token-Minting). Enthält `Retry-After`.
- **5xx:** keine Auth-Details leaken; bestehende Fehlerabbildung bleibt.

Health-Endpunkte (`/api/health`, `/healthz` der Dienste) bleiben ohne Authentifizierung und liefern keine sensitiven Daten.

### 5.4 Admin-Endpunkte (Browser, Session + CSRF)

Die Nutzerverwaltung liegt in Phase 1 in der App selbst (eigene `users`-Tabelle als Source of Truth, [ADR-011](../../adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md)): Alle vier Endpunkte erfordern eine gültige Session mit Rolle `admin`; zustandsändernde Requests (`POST`/`PATCH`/`DELETE`) erfordern zusätzlich ein gültiges CSRF-Token. Antworten enthalten nur öffentliche Nutzerfelder (`id`, `username`, `role`, `disabled`), nie Passwort-Hashes.

| Methode/Pfad | Auth | Zweck | Erfolg | Fehler |
|---|---|---|---|---|
| `GET /api/admin/users` | Session + Admin | Liste aller Nutzer | `200` | `401`, `403` |
| `POST /api/admin/users` | Session + Admin + CSRF | Nutzer mit `{"username":"…","password":"…","role":"admin\|user"}` anlegen (Passwort nur als Argon2id-Hash) | `201` | `401`, `403` (keine Admin-Rolle oder CSRF ungültig), `409` doppelter Nutzername, `422` ungültiger Body |
| `PATCH /api/admin/users/{id}` | Session + Admin + CSRF | `role`, `disabled` (Status) und/oder `password` ändern; mindestens ein Feld muss gesetzt sein | `200` | `401`, `403`, `400` Selbst-Aussperrung (eigenes Konto auf Nicht-Admin setzen oder deaktivieren), `404` unbekannte ID, `422` ungültiger Body |
| `DELETE /api/admin/users/{id}` | Session + Admin + CSRF | Nutzer löschen | `204` | `401`, `403`, `400` eigenes Konto löschen, `404` unbekannte ID |

Wird per `PATCH` die Rolle, der Status oder das Passwort eines Nutzers geändert, löscht das Frontend alle Sessions des Zielnutzers, sodass eine Neuanmeldung nötig ist (bei `DELETE` greift zusätzlich die Invalidierung über `ON DELETE CASCADE`). Die Startnutzer (`admin`, `user1`, `user2`) werden gemäß Abschnitt 6.1 beim Start des Frontend-Service idempotent aus `config/local-secrets.conf` geseedet; vorhandene Konten werden dabei nicht überschrieben.

## 6. Datenmodell

### 6.1 Tabelle `users`

```sql
CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    disabled BOOLEAN NOT NULL DEFAULT FALSE
);
```

- `username`: stabiler Login-Name (eindeutig, normalisiert, z. B. lower-case-Vergleich in der Anwendung).
- `password_hash`: Argon2id-Hash (kein Klartext-Passwort).
- `role`: `admin` oder `user`.
- `disabled`: deaktivierter Nutzer kann sich nicht anmelden; bestehende Sessions werden bei Deaktivierung/ Rollenwechsel gelöscht.
- Startnutzer (`admin`, `user1`, `user2` gemäß PDR) werden über einen einmaligen, idempotenten Seed-Mechanismus angelegt; Passwörter kommen ausschließlich aus `config/local-secrets.conf` (nicht versioniert).

### 6.2 Tabelle `sessions`

```sql
CREATE TABLE IF NOT EXISTS sessions (
    id_hash TEXT PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    csrf_secret TEXT NOT NULL,
    last_seen TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions (user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions (expires_at);
```

- Gespeichert wird nur der Hash der Session-ID (`id_hash`), nicht die rohe ID (Diebstahl der DB-Tabelle legt keine aktiven Session-IDs offen).
- `expires_at`: absolute Obergrenze; zusätzlich wird Inaktivität über `last_seen` geprüft.
- `csrf_secret`: serverseitiges Geheimnis für die Double-Submit-Prüfung.
- Aufräumen abgelaufener Sessions: periodisch im Frontend oder beim Zugriff (best-effort) plus Index auf `expires_at`.

### 6.3 Erweiterung `calculations`

Bestehende Tabelle wird per Migration erweitert:

```sql
-- Migration 001: Spalten ergänzen (owner_sub/owner_name zunächst nullable),
-- status mit DEFAULT, Altzeilen zuordnen und Index anlegen.
ALTER TABLE calculations
    ADD COLUMN IF NOT EXISTS owner_sub TEXT,
    ADD COLUMN IF NOT EXISTS owner_name TEXT,
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'done'
        CHECK (status IN ('done', 'error', 'timeout'));

UPDATE calculations SET owner_sub = 'admin' WHERE owner_sub IS NULL;

CREATE INDEX IF NOT EXISTS idx_calculations_owner_created_at_desc
    ON calculations (owner_sub, created_at DESC, id DESC);

-- Migration 003: restliche Altzeilen zuordnen und NOT NULL erzwingen.
UPDATE calculations SET owner_name = 'admin' WHERE owner_name IS NULL;
ALTER TABLE calculations ALTER COLUMN owner_sub SET NOT NULL;
ALTER TABLE calculations ALTER COLUMN owner_name SET NOT NULL;
```

- `owner_sub`: autoritativer Eigentümer, entspricht der stabilen Nutzer-Identität (z. B. `users.id` als String oder ein stabiler Subjektwert). Maßgeblich für Berechtigungen.
- `owner_name`: nur Anzeige, keine Berechtigungsquelle.
- `status`: `done` (Ergebnis vorhanden), `error` (berechnet/persistiert als Fehlerfall gemäß Vertrag), `timeout` (kein Stream-Ergebnis im Wartefenster; Eintrag für den Eigentümer sichtbar).
- **Migration Alt-Daten:** bestehende Einträge ohne Eigentümer werden `admin` zugeordnet (`owner_sub`/`owner_name` des Admin-Kontos). Nichts wird gelöscht oder verborgen. Danach gelten die Anzeige- und Retention-Regeln.
- **Retention (Phase-1-Regel, konsistent mit PDR):** die Begrenzung „neueste 10“ gilt für die Anzeige pro `user`. Eine automatische Lösch-Retention ist in Phase 1 bewusst **nicht** umgesetzt (TASK-27.3 ist abgeschlossen; der Code enthält keine automatische Löschung): Einträge bleiben bis zu einer manuellen Löschung erhalten. Einträge von `admin` werden nicht automatisch getrimmt.

## 7. Sicherheitsanforderungen

- **Passwörter:** nur als Argon2id-Hash speichern (Parameter nach aktuellem OWASP-Argon2id-Richtwert; konkrete Werte in der Implementierung festgelegt und getestet). Kein Klartext in DB, Logs oder Fehlermeldungen.
- **Session-Cookie:** `HttpOnly`, `SameSite=Lax`, `Path=/`; `Secure` nur bei TLS. Keine Session-ID in URL/Query/Body.
- **CSRF:** Double-Submit für alle zustandsändernden Browser-Requests (außer Login, das stattdessen strikt rate-limitiert ist). Bei Fehler `403` (gültige Session, aber fehlender/ungültiger CSRF-Token) bzw. `401` bei fehlender Session.
- **Session-Lebensdauer:** absolute Grenze und Inaktivitäts-Timeout serverseitig; der Logout beendet in Phase 1 nur die aktuelle Session (Standardverhalten eines BFF-Logouts, das das Session-Cookie des Browsers beendet). Bei Deaktivierung oder Rollenwechsel werden dagegen alle Sessions des betroffenen Nutzers gelöscht. Das Beenden aller Sessions des Nutzers auch beim Logout bleibt eine bewusst dokumentierte, spätere Option.
- **Rollenwechsel:** erzwingt Neuanmeldung (Session-Invalidierung, siehe oben). Bereits ausgestellte dienst-interne Tokens laufen wegen kurzer TTL (≤ 60 s) von selbst aus.
- **Dienst-Tokens:** kurzlebig, RS256, Claims `iss`, `exp`, `iat`, `sub`, `aud`, `typ=at+jwt` (+ `scope` wo nötig). Empfänger prüfen Signatur über JWKS, `iss`, `exp`, `aud`, `typ` und (bei calcops) `scope`. `id_token`-artige Token werden nicht akzeptiert (es gibt keine).
- **Eigentümer:** `owner_sub`/`owner_name` werden ausschließlich serverseitig aus der verifizierten Identität abgeleitet; ein vom Client gelieferter Eigentümer wird ignoriert.
- **Rate-Limits:** Login pro IP/Benutzerkonto begrenzen (z. B. feste Fenster-/Token-Bucket-Grenze); OTLP-Token-Minting pro Session begrenzen. 429 mit `Retry-After`.
- **Fail-closed:** fehlt die Auth-Konfiguration (Schlüssel, DB, JWKS), schlagen geschützte Endpunkte mit Fehler fehl statt offen zu werden. Health-Endpunkte bleiben ausgenommen.
- **Secrets:** keine Secrets/Passwörter/Keys im Repo. Versioniert nur `config/env-template`; lokale Werte in `config/local-secrets.conf` (gitignored). Geheimes Signiermaterial nie einchecken.
- **Keine rohen IP-Adressen/Secrets in Dokumentation/Logs.**
- **Eingabevalidierung:** bestehende Dezimal-/SOAP-Validierung bleibt; Login-Body streng schema-validiert (nur `username`, `password`, keine unbekannten Felder).

## 8. Fehlersemantik und Logging

- Fehlermeldungen an Clients sind deutsch, knapp und enthalten keine internen Details, Stacktraces, SQL-Fehler oder Token-Inhalte.
- Login-Fehler sind einheitlich („Anmeldung fehlgeschlagen.“) unabhängig davon, ob Nutzername oder Passwort falsch ist.
- Logs enthalten **keine** Passwörter, Session-IDs, Bearer-Tokens, CSRF-Secrets oder geheime JWKS-Signierschlüssel. Erlaubt sind pseudonyme Ereignisfelder (`user_id`/`owner_sub`, Rolle, Request-ID/Trace-ID, Zeit, Ergebniscode).
- Sicherheitsrelevante Ereignisse werden strukturiert geloggt: Login Erfolg/Fehlschlag, Logout, Session abgelaufen/invalidiert, Rollenwechsel, Nutzer deaktiviert, Autorisierungsfehler (401/403/404-Entscheidung), Rate-Limit.

## 9. Teststrategie

- **Unit:** Passwort-Hashing/Verifikation (Argon2id, falsches Passwort, Rehash-Parameter), Session-Erzeugung/Prüfung (Ablauf, Inaktivität, Hashing), Rollen-Leseregeln (user 10 eigene, admin Union max 30 je Nutzer), Token-Erzeugung/Prüfung (`iss`/`exp`/`aud`/`typ`/`scope`, falsche Audience, abgelaufen), CSRF-Prüfung.
- **Integration:** Login/Logout/Session-Roundtrip, geschützte Endpunkte ohne Session → 401, CSRF fehlt/ falsch → 403/401 gemäß Vertrag, `user` sieht keine fremden Einträge, `admin` sieht Union, Einzelabruf fremd → 404 (identisch zu nicht vorhanden), deaktivierter Nutzer kann nicht einloggen, Rollenwechsel invalidiert Session, Backend/calcops lehnen fehlendes/falsches Token ab.
- **Browser-E2E (Playwright):** Login-Flow, Abmeldung, Rechnen nach Login, eigener Verlauf sichtbar, zweiter Nutzer sieht eigenen Verlauf nicht (Parallel-Isolation), Admin-Leseregel.
- **Negativtests:** abgelaufenes/manipuliertes Token, falsche `aud`, falscher `iss`, fehlender `scope` bei calcops, Token-Replay nach Logout (Session gelöscht), SQL-Injection-artige Eingaben in Login-Feldern, Rate-Limit greift.
- **TDD:** jeder Verhaltenspunkt startet mit fehlschlagendem Test (RED) vor der Implementierung.

## 10. Phasen

| Phase | Task | Inhalt |
|---|---|---|
| 1 | TASK-27.3 | Datenmodell/Migration: `users`, `sessions`, Erweiterung `calculations` (`owner_sub`, `owner_name`, `status`, Index), Seed-Mechanismus, Retention-Regel konkretisieren. |
| 2 | TASK-27.6 | Frontend/BFF: Login/Logout/Session, CSRF, Passwort-Prüfung, lokaler Token-Aussteller + JWKS, Admin-Nutzerverwaltung, Browser-API-Schutz. |
| 3 | TASK-27.7 | Backend: Bearer-Token-Prüfung (`aud=backend`), `owner` serverseitig aus Token, Persistenz der Owner-/Status-Felder, 401/403/404-Semantik. |
| 4 | TASK-27.8 | calcops: Bearer-Token-Prüfung (`aud=calcops`, `scope=invoke`), fail-closed. |
| 5 | TASK-27.9 | OTLP-Eingang: Session-geschützter Browser-Pfad, dienst-interner Token `aud=otlp-collector`, Rate-Limit, keine Token-Leaks. |
| 6 | TASK-27.10 | Tests: Unit/Integration/Playwright/Negativtests gemäß Abschnitt 9, Evidence. |

Die Phasen bauen aufeinander auf (Datenmodell zuerst). Schnittstellen werden über den in Abschnitt 5 festgelegten Vertrag stabil gehalten.

## 11. Abweichungen zu Rust/Java

| Thema | Rust/Java (Referenz) | Dieses Projekt (Phase 1) | Begründung |
|---|---|---|---|
| Identity Provider | Rauthy (OIDC) im Compose-Setup, Login-Seite des IdP | Kein externer IdP; lokaler Benutzer-Store (`users`) + Session im BFF | Kleine lokale Referenzumgebung; vermeidet 0.x-IdP-Betrieb, Seeding-Komplexität und OIDC-Client-Management. Migration zu OIDC bleibt möglich (ADR-009). |
| Login-Protokoll | OIDC Authorization Code + PKCE, BFF-Callback | Einfaches Session-Login (`POST /api/login`) mit serverseitiger Session | Kein OIDC-Provider vorhanden; gleicher Sicherheitskern (Server-Session, kein Token im Browser-JS). |
| Token-Ausstellung | IdP stellt Access-Tokens aus; Token-Exchange im BFF | Frontend stellt selbst kurzlebige RS256-Dienst-Tokens aus (JWKS) | Ermöglicht denselben Prüfvertrag für Backend/calcops/OTLP ohne externen IdP. |
| mTLS / interne Transportabsicherung | Nicht als mTLS gefordert; aber TLS-Terminierung außen über nginx/step-ca | Kein mTLS in Phase 1; interne Dienste im Podman-Netz | Podman-Compose-Lokalsetup; Komplexität/Cert-Handling nicht verhältnismäßig. Risiko im Threat Model benennen. |
| TLS-Zwang | Extern nur `https://localhost:8443` (Rust) | Lokale Entwicklung auch ohne TLS; `Secure`-Cookie nur bei TLS | Dev-Ergonomie lokal; Produktion/gehärteter Betrieb kann TLS-Termination vorschalten (bestehendes nginx). |
| OTLP-Auth | Collector prüft OIDC/JWKS gegen IdP | Frontend proxyt/mintet OTLP-Token (`aud=otlp-collector`); Collector-Prüfung optionaler Ausbau | Kein externer IdP; trotzdem kein offener OTLP-Pfad ohne Session. |
| Nutzerquelle | Rauthy ist Quelle der Wahrheit, keine `users`-Tabelle | PostgreSQL `users`-Tabelle ist Quelle der Wahrheit | Konsequenz aus „kein externer IdP“. |
| Rollenmodell/Historieregeln | `admin`/`user`, per-User-Historie, 404 ohne Offenbarung | Identisch übernommen | Produktregel aus PDR-001 / Schwesterprojekt-Entscheidungen. |

## 12. Offene Punkte

- Konkrete Argon2id-Parameter (Memory/Iterationen/Parallelismus) werden in TASK-27.6 anhand der Laufzeitumgebung festgelegt und im Code als Konstanten dokumentiert.
- Ob OTLP in Phase 1 per Frontend-Proxy mit Session-Prüfung oder per gemintetem Browser-Token umgesetzt wird, entscheidet die Implementierung in TASK-27.9 bei gleichem Prüfvertrag.
- Automatische DB-Retention: entschieden – in Phase 1 **keine** automatische Löschung alter `user`-Einträge jenseits der neuesten 10 (nur Anzeigegrenze; TASK-27.3 abgeschlossen, Code ohne Retention-Löschung). Die Historie bleibt bis zu einer manuellen Löschung erhalten.
- Schlüsselrotation für den lokalen Aussteller (mehrere aktive `kid`s) ist vorgesehen, aber operativ in Phase 1 manuell.

---

*Status: Umgesetzt (Phase 1, akzeptiert). Referenziert von ADR-009, ADR-010 und ADR-011; Umsetzungsstand siehe [`docs/auth.md`](../../auth.md).*
