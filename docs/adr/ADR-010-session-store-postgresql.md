# ADR-010: Session-Store in PostgreSQL

- Datum: 2026-12-15
- Status: Akzeptiert

## Kontext

[ADR-009](ADR-009-lokale-session-auth-und-token-aussteller.md) legt eine serverseitige Browser-Session im BFF fest. Dafür wird ein persistenter, abfragbarer Speicher benötigt, der Session-Erzeugung, Lookup, Ablauf, Inaktivitätsprüfung und gezielte Invalidierung (Logout der aktuellen Session; bei Rollenwechsel und Deaktivierung aller Sessions eines Nutzers) unterstützt.

Das Projekt betreibt bereits PostgreSQL (`db`) als autoritative Datenbank für Berechnungen und Redis (`mq`) für den Ergebnisfluss.

## Entscheidung

- Sessions werden in PostgreSQL in der Tabelle `sessions` gespeichert (siehe Spezifikation Abschnitt 6.2). Gespeichert wird nur `id_hash` (Hash der Session-ID), nicht die rohe ID.
- Die Tabelle referenziert `users(id)` mit `ON DELETE CASCADE`. Indizes liegen auf `user_id` und `expires_at`.
- Ablauf/Invalidierung ist serverseitig maßgeblich: abgelaufene oder gelöschte Sessions sind ungültig, auch wenn ein Cookie noch vorhanden ist.
- Aufräumen abgelaufener Sessions erfolgt best-effort (periodisch oder beim Zugriff); Korrektheit hängt nicht vom Cleanup ab, sondern von der Prüfung bei jedem Request.

Verworfene Alternativen:

- **Redis als Session-Store:** Schneller Lookup und natürliche TTL, aber zusätzlicher Betriebszustand für Auth, keine gemeinsame Transaktionsgrenze mit `users`/Audit-Daten, und Redis ist im Projekt aktuell als flüchtiger Ergebnis-Transport (ohne Persistenz) konfiguriert.
- **Nur In-Memory im Frontend-Prozess:** Verlust aller Sessions bei Neustart; erschwert horizontale Skalierung und Tests mit kontrolliertem Zustand.
- **Signierte zustandslose Cookies (kein Server-Store):** Invalidierung bei Logout/Rollenwechsel/Deaktivierung nicht zuverlässig ohne Denylist; widerspricht der Anforderung „Rollenwechsel erzwingt Neuanmeldung“.

## Konsequenzen

- **Positiv:** Ein Datenspeicher für Nutzer und Sessions; einfache, deterministische Integrationstests gegen PostgreSQL. Gezielte Invalidierung per SQL (`DELETE FROM sessions WHERE user_id = ...`).
- **Positiv:** Rohes Session-Secret verlässt den Browser nicht in speicherbarer Form; DB-Leak legt keine verwendbaren Session-IDs offen.
- **Negativ:** Jeder authentifizierte Browser-Request benötigt einen Session-Lookup (mit Index effizient). `last_seen`-Updates erzeugen Schreiblast; kann später auf „touch nur nach Intervall“ optimiert werden.
- **Negativ:** Cleanup-Job/Strategie muss definiert werden, damit die Tabelle nicht unbegrenzt wächst.

## Verweise

- Spezifikation: [`docs/superpowers/specs/2026-12-15-auth-multiuser-design.md`](../superpowers/specs/2026-12-15-auth-multiuser-design.md), Abschnitt 4.3 und 6.2
- [ADR-009](ADR-009-lokale-session-auth-und-token-aussteller.md)
