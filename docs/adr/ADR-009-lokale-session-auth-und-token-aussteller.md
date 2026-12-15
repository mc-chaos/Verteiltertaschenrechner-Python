# ADR-009: Lokale Session-Auth im BFF plus lokaler RS256-Token-Aussteller

- Datum: 2026-12-15
- Status: Akzeptiert

## Kontext

Das Projekt ist bisher anonym (kein Login, globale Historie, keine Authentifizierung der Dienstaufrufe). TASK-27 verlangt Multi-User-Auth mit Rollen (`admin`/`user`), per-User-Historie und Absicherung von WebUI, Frontend (BFF), Backend (SOAP), calcops und OTLP-Eingang.

Die Schwesterprojekte lösen dies mit Rauthy als OIDC-IdP im Compose-Setup, BFF-Session, Token-Exchange und JWKS-Prüfung je Dienst:

- `Verteilter-Taschenrechner-rust`: [PDR-002](https://github.com/mc-chaos/Verteiltertaschenrechner-Rust/blob/main/docs/pdr-0002-auth-rollen-und-per-user-historie.md) / [ADR-002](https://github.com/mc-chaos/Verteiltertaschenrechner-Rust/blob/main/docs/adr-0002-auth-idp-tls.md) / `docs/design-auth.md` (Rauthy, PKCE, BFF, Token-Exchange, `aud` je Dienst, OTLP-`aud=otlp-collector`).
- `Verteilter-Taschenrechner-Java`: ADR/PDR-Set um OIDC/Rauthy mit gleichem Rollen- und Eigentümermodell (`owner_sub`/`owner_name`/`status`, 404 ohne Offenbarung).

Für dieses kleine lokale Python-Referenzprojekt ist ein externer IdP in Phase 1 betrieblich schwerer (zusätzlicher Dienst, Client-Seeding, 0.x-Version, mehr Konfiguration) als der fachliche Nutzen rechtfertigt.

## Entscheidung

- **Phase 1:** Das Frontend ist BFF und Session-Inhaber. Anmeldung per `POST /api/login` gegen lokalen Benutzer-Store in PostgreSQL (`users`, Argon2id-Passwort-Hash). Die Session ist serverseitig (PostgreSQL `sessions`), der Browser hält nur eine opake Session-ID als `HttpOnly`-Cookie. Keine Access-Tokens im Browser-JavaScript.
- **Dienst-interne Auth:** Das Frontend ist zugleich lokaler RS256-Token-Aussteller. Es stellt kurzlebige, audience-gebundene JWTs aus (`iss`, `exp`, `iat`, `sub`, `aud`, `typ=at+jwt`, optional `scope`) und veröffentlicht den öffentlichen Schlüssel als JWKS unter `GET /auth/jwks`. Backend prüft `aud=backend`, calcops `aud=calcops` + `scope=invoke`, OTLP-Eingang `aud=otlp-collector`. Empfänger verifizieren Signatur und Claims selbst (fail-closed).
- **Kein OIDC/SSO in Phase 1.** Kein Authorization-Code-Flow, kein PKCE, kein externer JWKS-Fetch.

Verworfene Alternativen:

- **Rauthy/Keycloak wie Rust/Java:** Volle OIDC-Funktion, aber zusätzlicher Dienst, Client-/Realm-Seeding, Secret-Management und 0.x-/Footprint-Kosten für ein lokales Lernprojekt. Als spätere Erweiterung vorgesehen.
- **Statische Shared Secrets pro Dienst:** Einfach, aber keine Aufrufer-Identität, keine kurze Lebensdauer/Rotation pro Request, schlechte Grundlage für Eigentümer-Ableitung.
- **Bearer-Token im Browser:** Vergrößert XSS-Angriffsfläche; widerspricht dem BFF-Muster der Schwesterprojekte.

## Konsequenzen

- **Positiv:** Keine externe IdP-Abhängigkeit; lokales Setup bleibt klein. Der Prüfvertrag (JWKS, `iss`/`exp`/`aud`/`typ`) ist kompatibel zu einem späteren OIDC-Issuer. Eigentümer-Ableitung und dienst-interne Autorisierung sind testbar ohne OIDC-Infrastruktur.
- **Positiv:** Browser hält kein Access-Token; Session-Invalidierung bei Logout/Rollenwechsel/Deaktivierung ist direkt wirksam.
- **Negativ:** Eigenes Auth-Codevolumen (Passwort-Hashing, Session-Store, Token-Aussteller, Schlüsselrotation) muss korrekt implementiert und getestet werden.
- **Negativ:** Kein SSO, keine Föderation, keine externen Identitäten in Phase 1.
- **Risiko:** Schlüsselmaterial des Ausstellers darf nicht ins Repo gelangen; Verlust/Fehlkonfiguration muss fail-closed wirken.

## Verweise

- Spezifikation: [`docs/superpowers/specs/2026-12-15-auth-multiuser-design.md`](../superpowers/specs/2026-12-15-auth-multiuser-design.md)
- Schwesterprojekt Rust: `docs/design-auth.md`, `docs/adr-0002-auth-idp-tls.md`, `docs/pdr-0002-auth-rollen-und-per-user-historie.md`
- Schwesterprojekt Java: `docs/adr/` (OIDC/Rauthy-Entscheidungen), `docs/pdr/`
- Nachfolger/Ergänzung: [ADR-010](ADR-010-session-store-postgresql.md), [PDR-001](../pdr/PDR-001-auth-rollen-und-per-user-historie.md)
