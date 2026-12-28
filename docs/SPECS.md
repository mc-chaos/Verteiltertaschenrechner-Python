# Spezifikation — Verteilter Taschenrechner

[README](../README.md) → [docs/index.md](index.md) → **SPECS.md**

> Überblick über die Anforderungen des Projekts. Die maßgeblichen
> Spezifikationen liegen unter `docs/superpowers/specs/`; bei Widersprüchen
> gilt die jeweilige Spezifikation.

## 1. Zweck und Geltungsbereich

Der Verteilter Taschenrechner ist ein Referenz- und Testprojekt für
Multi-Agent-Orchestrierung, Spec-Driven Development, isolierte Git-Worktrees
und durchgängige OpenTelemetry-Instrumentierung. Die Anwendung führt die
Grundrechenarten in getrennten Containern aus, speichert die Historie je
Nutzer in PostgreSQL und stellt die Oberfläche als zweigeteilte WebUI bereit.

- **Geltungsbereich:** `webui`, `frontend`, `backend`, `calc-add`, `calc-sub`,
  `calc-mul`, `calc-div`, `db`, `mq`, `otel-collector`, `oteltui` sowie die
  lokale Governance (Hooks, Backlog, Tests)
- **Version:** `0.1.0`
- **Status:** umgesetzt und am 2026-12-18 abgenommen (siehe
  [README](../README.md) und [abnahme.md](abnahme.md))

## 2. Zusammenfassung

Die WebUI sendet Berechnungen als JSON an das `frontend`. Das `frontend`
übergibt sie per gRPC an das `backend`, das die passende calcops-Komponente
aufruft, das Ergebnis zuerst in PostgreSQL speichert und danach über Redis
Streams bereitstellt. Die Authentifizierung erfolgt über eine lokale
Session im Browser (BFF) mit CSRF-Schutz; zwischen den Diensten werden
kurzlebige RS256-Tokens mit je einer Audience verwendet. Traces, Metriken und
Logs werden durchgehend per OTLP an den Collector exportiert.

## 3. Ziele und Nicht-Ziele

### Ziele

- Selbstgeschlossenheit: alle Dateien, Caches und Worktrees unter der
  Git-Wurzel.
- Klare Komponentenarchitektur mit getrennten Containern und genau einem
  veröffentlichten Host-Port (`webui` auf Loopback).
- Fachlich korrekte Dezimalarithmetik mit definierter Formatierung und
  Null-Regel.
- Multi-User-Betrieb mit Rollen `admin`/`user`, Session-Auth und
  per-User-Historie.
- Asynchroner Berechnungsfluss mit Persistenz vor Nachricht und
  nachvollziehbarer Teilfehler-Semantik.
- Durchgängige Telemetrie mit Korrelation vom Browser bis zur Datenbank.
- Produktionsnahe Governance mit Hooks, Qualitätsschranken, Backlog und
  reproduzierbarer Python-3.12-Umgebung.

### Nicht-Ziele

- Externer Identity Provider, SSO, Self-Service-Registrierung,
  Passwort-Reset per E-Mail oder Mehr-Faktor-Authentifizierung (Phase 1).
- Freitext-Formelparser mit Klammern oder Operator-Präzedenz.
- Externe CI-Runner für Deployment und Release, Cloud- oder
  Kubernetes-Deployment.

## 4. Funktionale Anforderungen

| ID | Anforderung | Priorität | Akzeptanzkriterium |
|----|-------------|-----------|--------------------|
| FR-001 | Grundrechenarten `+`, `-`, `*`, `/` mit endlichen Dezimalzahlen in `[-1e12, 1e12]` und höchstens 10 Nachkommastellen | Muss | Ergebnisse mit `Decimal`, `ROUND_HALF_UP`, Festkomma ohne nachgestellte Nullen; `NaN`, `Inf` und Bereichsüberschreitungen werden abgelehnt |
| FR-002 | Division durch null abweisen | Muss | `operator = "/"` und `operand_b = 0` (auch `-0.0`) führt zu HTTP `422`, kein DB-Eintrag |
| FR-003 | Anmeldung, Session und Abmeldung im BFF | Muss | Login/Session/Logout mit `HttpOnly`-Session-Cookie und CSRF-Schutz; anonyme Aufrufe von `/api/calculate` und `/api/history` erhalten `401` |
| FR-004 | Rollen und per-User-Historie | Muss | `user` sieht die neuesten 10 eigenen Einträge; `admin` sieht die Union der neuesten 10 je Nutzer (max. 30); fremde `done`/`error`-Einträge sind nur für `admin` lesbar, fremde `timeout`-Einträge auch für `admin` nicht |
| FR-005 | Admin-Nutzerverwaltung | Muss | `admin` kann Konten und Rollen verwalten; Rollenwechsel, Deaktivierung und Passwortänderung invalidieren Sessions |
| FR-006 | Asynchroner Berechnungsfluss | Muss | REST im Frontend, gRPC Frontend→Backend, HTTP/JSON Backend→calcops, DB-Insert vor Redis-Stream-Veröffentlichung, Ergebnisabholung über `XREAD` |
| FR-007 | Zweigeteilte WebUI | Muss | Eingabe und aktuelles Ergebnis oben, Historie mit Zeitstempel unten; horizontale Teilung und stabile DOM-Selektoren sind E2E-geprüft |
| FR-008 | Eingabevalidierung im Backend | Muss | Pydantic-Modelle und `parse_operand` validieren Operanden; ungültige Eingaben werden mit gRPC `INVALID_ARGUMENT` / HTTP `422` beantwortet |
| FR-009 | Telemetrie | Muss | Traces, Metriken und Logs werden korreliert über OTLP exportiert; Browser-Traces werden gebündelt gesendet, PostgreSQL liefert Telemetrie über `pg_otel` |

## 5. Nicht-funktionale Anforderungen

| ID | Anforderung | Kategorie | Zielwert |
|----|-------------|-----------|----------|
| NFR-001 | Minimale Netzexposition | Sicherheit | Nur `webui` veröffentlicht einen Host-Port auf Loopback; `frontend`, `backend`, calcops, `db`, `mq`, `otel-collector` und `oteltui` sind nur intern erreichbar |
| NFR-002 | Netzsegmentierung | Sicherheit | `frontend` und `otel-collector` gehören `edge_net` und `core_net` an; alle übrigen Dienste nur ihrem jeweiligen Netz |
| NFR-003 | Keine Secrets im Repository | Sicherheit | Nur `config/env-template` mit Platzhaltern ist versioniert; `config/local-secrets.conf` ist git-ignoriert |
| NFR-004 | Gehärtete Container | Sicherheit | Schreibgeschütztes Root-Dateisystem (soweit dokumentiert), `/tmp` als `tmpfs`, Capability-Verzicht, `no-new-privileges`, feste Image-Tags, Non-Root-UIDs |
| NFR-005 | Qualitätsschranken | Qualität | `shellcheck`, `taplo`, `yamllint`, `ruff`, `pyright`, `pytest` und `bats` laufen grün; Hooks sind installiert |
| NFR-006 | Reproduzierbarkeit | Betrieb | Python 3.12 im `.venv` und in den Containern; Abhängigkeiten über `uv.lock` gepinnt |
| NFR-007 | Selbstgeschlossenheit | Betrieb | Caches, temporäre Daten und Worktrees bleiben unter der Git-Wurzel (`tmp/`, `.venv/`, `worktrees/`) |

## 6. User Stories

User Stories erhalten fortlaufende IDs im Format `US-001`, `US-002` usw.

### US-001: Berechnung ausführen

- **Akteur:** angemeldeter Nutzer (`user` oder `admin`)
- **Ziel:** Eine Rechnung mit zwei Operanden und einem Operator abschicken und das Ergebnis sehen.
- **Nutzen:** Die Grundrechenarten stehen zuverlässig und mit definierter Präzision zur Verfügung.
- **Abnahmekriterien:**
  - [ ] `POST /api/calculate` liefert für gültige Eingaben das formatierte Ergebnis.
  - [ ] Division durch null und ungültige Eingaben werden abgewiesen.
  - [ ] Das Ergebnis wird in der Historie angezeigt.
- **Epic:** siehe Backlog
- **Umsetzende Tasks:** siehe Backlog

### US-002: Eigene Historie einsehen

- **Akteur:** angemeldeter Nutzer
- **Ziel:** Die eigenen letzten Berechnungen sehen.
- **Nutzen:** Frühere Ergebnisse bleiben nachvollziehbar.
- **Abnahmekriterien:**
  - [ ] `GET /api/history` liefert für `user` die neuesten 10 eigenen Einträge.
  - [ ] Fremde Einzelabrufe antworten mit `404`.
- **Epic:** siehe Backlog
- **Umsetzende Tasks:** siehe Backlog

### US-003: Benutzer verwalten

- **Akteur:** `admin`
- **Ziel:** Konten anlegen, Rollen ändern und deaktivieren.
- **Nutzen:** Der Zugang zur Anwendung bleibt kontrollierbar.
- **Abnahmekriterien:**
  - [ ] Admin-Endpunkte prüfen Rolle, CSRF und Selbst-Aussperrung.
  - [ ] Rollenwechsel, Deaktivierung und Passwortänderung invalidieren Sessions.
- **Epic:** siehe Backlog
- **Umsetzende Tasks:** siehe Backlog

## 7. Schnittstellen und Daten

- **Schnittstellen:** siehe [architecture.md](architecture.md)
- **Datenmodell:** [`calculations`, `users`, `sessions`](architecture.md#datenmodell);
  Details zur Authentifizierung in [auth.md](auth.md#datenmodell)

## 8. Randbedingungen und Annahmen

- **Technische Randbedingungen:** Linux mit Rootless Podman und
  `podman-compose`, Python 3.12, `uv`, PostgreSQL 16.6 mit `pg_otel`, Redis 7,
  Nginx unprivileged mit OTel-Modul, OpenTelemetry Collector Contrib,
  `otel-tui`.
- **Annahmen:** Das System ist ein lokales Entwicklungs- und Referenz-Setup.
  Der Browser-Zugriff erfolgt über Loopback ohne TLS-Terminierung; die
  internen Dienste teilen sich lokale Secrets aus
  `config/local-secrets.conf`. Ein automatisierter Backup-/Restore-Dienst ist
  nicht Teil des Stacks.

## 9. Abnahmekriterien

- [x] `scripts/doctor.sh` endet mit Exit `0`.
- [x] `shellcheck`, `taplo`, `yamllint`, `ruff`, `pyright`, `pytest` und `bats`
  laufen grün.
- [x] `main` ist technisch gegen direkte Pushes geschützt.
- [x] Die E2E-Suite prüft den einzigen exponierten Port, die horizontale
  Zweiteilung und eine fehlerfreie Telemetrie-Zustellung (`accepted_spans > 0`,
  `failed_spans == 0`).
- [x] Die menschliche Abnahme ist dokumentiert in [abnahme.md](abnahme.md).

## 10. Offene Fragen

- [ ] Keine offenen fachlichen Fragen. Technische Härtungspunkte und bewusst
  akzeptierte Restrisiken stehen in [security.md](security.md) und
  [threat-model.md](threat-model.md).

## 11. Referenzen

- [docs/index.md](index.md) — Dokumentations-Index
- [docs/PROJECT.md](PROJECT.md) — Projektübersicht
- [docs/architecture.md](architecture.md) — Architektur
- [docs/auth.md](auth.md) — Authentifizierung und Rollen
- [docs/security.md](security.md) — Sicherheit und Threat Model
- [Grundspezifikation](superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md)
- [calcops-Spezifikation](superpowers/specs/2026-12-09-calcops-design.md)
- [Auth-Spezifikation](superpowers/specs/2026-12-15-auth-multiuser-design.md)

## 12. Änderungshistorie

| Datum | Version | Änderung | Autor |
|-------|---------|----------|-------|
| 2026-12-28 | 0.1.0 | Aus dem Template übernommen und an den Projektstand angepasst (TASK-48) | governance |
