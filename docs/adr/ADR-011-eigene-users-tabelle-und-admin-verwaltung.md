# ADR-011: Eigene `users`-Tabelle und Admin-Verwaltung

- Datum: 2026-12-16
- Status: Akzeptiert

## Kontext

[ADR-009](ADR-009-lokale-session-auth-und-token-aussteller.md) legt für
Phase 1 einen lokalen Token-Aussteller im Frontend fest: kein externer
Identity Provider, Anmeldung gegen einen lokalen Benutzer-Store in
PostgreSQL und eine serverseitige Browser-Session. Damit stellt sich die
Frage, wo Konten, Rollen und Passwort-Hashes in Phase 1 geführt werden und
wie eine Administration Konten anlegt, ändert und entfernt.

Die Schwesterprojekte begründen ihre Auth-Architektur ebenfalls aus
Rauthy/OIDC, behandeln den IdP dort aber als Source of Truth für die
Nutzer. Eine Admin-CRUD-Endpunktschnittstelle in der jeweiligen App selbst
gibt es in diesen Projekten nicht; Nutzerverwaltung ist IdP-Aufgabe. Für
dieses Projekt entfällt der IdP in Phase 1, sodass eine eigene
Nutzerquelle und eine Verwaltung über die App nötig werden. Die
Produktregeln (Rollen `admin`/`user`, Startnutzer `admin`, `user1`,
`user2`, Session-Invalidierung bei Rollenwechsel und Deaktivierung) stehen
in [PDR-001](../pdr/PDR-001-auth-rollen-und-per-user-historie.md) und in der
[Design-Spezifikation](../superpowers/specs/2026-12-15-auth-multiuser-design.md)
(Abschnitte 3, 5 und 6.1).

## Entscheidung

- **Phase 1: Die eigene `users`-Tabelle ist Source of Truth.** Konten,
  Rollen (`admin`/`user`), `disabled`-Status und Argon2id-Passwort-Hashes
  liegen in PostgreSQL (`users`, Spezifikation Abschnitt 6.1). Es gibt in
  Phase 1 keinen externen IdP und kein statisches Shared-Secret als
  Nutzer- oder Dienst-Authentifizierung; der dienst-interne Vertrag bleibt
  der lokale RS256-Aussteller aus ADR-009.
- **Admin-CRUD unter `/api/admin/users`** (nur Session mit Rolle `admin`;
  zustandsändernde Requests zusätzlich mit CSRF-Token):
  - `GET /api/admin/users` — Liste aller Nutzer ohne Passwort-Hashes
    (`200`).
  - `POST /api/admin/users` — Nutzer mit `username`, `password` und `role`
    anlegen (`201`); das Passwort wird nur als Argon2id-Hash gespeichert.
  - `PATCH /api/admin/users/{id}` — `role`, `disabled` (Status) und/oder
    `password` ändern; mindestens ein Feld muss gesetzt sein (`200`).
  - `DELETE /api/admin/users/{id}` — Nutzer löschen (`204`).
- **Fehlersemantik der Admin-Endpunkte:**
  - `401` ohne gültige Session,
  - `403` für gültige Session ohne Admin-Rolle sowie bei fehlendem oder
    ungültigem CSRF-Token auf zustandsändernden Requests,
  - `404` bei unbekannter Nutzer-ID (PATCH/DELETE),
  - `409` bei doppeltem Nutzernamen (POST),
  - `400` gegen Selbst-Aussperrung: Das eigene Konto kann per PATCH weder
    auf eine Nicht-Admin-Rolle gesetzt noch deaktiviert werden und per
    DELETE nicht gelöscht werden,
  - `422` bei ungültigem Body (z. B. unbekannte Felder, leere Pflichtfelder,
    ungültige Rolle oder leeres PATCH-Objekt).
- **Session-Invalidierung des Zielnutzers:** Wird per PATCH die Rolle, der
  Status (`disabled`) oder das Passwort geändert, löscht das Frontend alle
  Sessions des Zielnutzers (`delete_for_user`); ein Wechsel der Rechte oder
  des Passworts gilt daher erst nach einer Neuanmeldung. Auch DELETE
  invalidiert die Sessions des entfernten Nutzers (zusätzlich greift
  `ON DELETE CASCADE` von `sessions` auf `users`).
- **Seed der Startnutzer:** Beim Start des Frontend-Service werden die
  konfigurierten Startnutzer (`admin`, `user1`, `user2`) idempotent
  angelegt. Die Klartext-Passwörter kommen aus der nicht versionierten
  lokalen Konfiguration `config/local-secrets.conf` (im Frontend als
  Umgebungsvariablen `SEED_ADMIN_PASSWORD`, `SEED_USER1_PASSWORD` und
  `SEED_USER2_PASSWORD`); vorhandene Konten werden nicht überschrieben
  (`ON CONFLICT DO NOTHING`).

## Konsequenzen

- **Positiv:** Die Nutzerverwaltung ist ohne zusätzlichen IdP-Dienst
  vollständig nutzbar und testbar; Rechteänderungen wirken sofort, weil
  betroffene Sessions serverseitig gelöscht werden.
- **Positiv:** Der Admin-Vertrag ist eng geschnitten (öffentliche Antwort
  ohne Passwort-Hash, einheitliche Fehlercodes, Selbst-Aussperrung per
  `400` verhindert) und an die bestehende BFF-Session- und CSRF-Prüfung
  gebunden.
- **Negativ:** Die App trägt eigenes Auth-Codevolumen (Nutzer-Repository,
  Admin-Endpunkte, Seed) und muss Konten, Hash-Parameter und
  Session-Invalidierung selbst korrekt betreiben.
- **Restrisiko:** Mit einem künftigen externen IdP muss diese
  App-Nutzerverwaltung abgelöst beziehungsweise stillgelegt werden, damit
  nicht zwei Quellen der Wahrheit nebeneinander bestehen. Der Seed über
  lokale Konfigurationswerte bleibt bis dahin eine betriebliche
  Sorgfaltspflicht; die Passwortsicherheit hängt an der Geheimhaltung von
  `config/local-secrets.conf`.

## Alternativen

- **Rauthy/OIDC-IdP als Source of Truth (wie in den Schwesterprojekten):**
  Volle IdP-Funktion, aber zusätzlicher Betrieb, Client-Seeding und
  OIDC-Client-Management. In Phase 1 verworfen; als späterer Migrationspfad
  in [ADR-009](ADR-009-lokale-session-auth-und-token-aussteller.md) und in
  der Spezifikation (Abschnitt 2 und 11) ausdrücklich vorgesehen.
- **Nutzerverwaltung nur über direkten Datenbankzugriff oder Seed:**
  Kein Admin-Endpunkt; jede Anlage, Deaktivierung oder Passwortänderung
  erforderte SQL- oder Neustart-Eingriffe und wäre fehleranfällig und
  schwer testbar.
- **Statisches Shared-Secret für Admin-Aktionen:** Keine Identität, keine
  Rollenprüfung und keine gezielte Session-Invalidierung je Nutzer;
  verworfen.

## Verweise

- [PDR-001](../pdr/PDR-001-auth-rollen-und-per-user-historie.md)
- [ADR-009](ADR-009-lokale-session-auth-und-token-aussteller.md),
  [ADR-010](ADR-010-session-store-postgresql.md)
- Spezifikation: [`docs/superpowers/specs/2026-12-15-auth-multiuser-design.md`](../superpowers/specs/2026-12-15-auth-multiuser-design.md),
  Abschnitte 5.4 und 6.1
- Umsetzung: `services/frontend/app.py` (Admin-Endpunkte),
  `services/frontend/auth/users.py`, `services/frontend/auth/seed.py`,
  `services/frontend/config.py` (`seed_accounts`)
