# PDR-001: Authentifizierung, Rollen und per-User-Historie

- Datum: 2026-12-15
- Status: Akzeptiert
- Autor: governance
- Task-ID: TASK-27

## Produktkontext

Das Projekt ist heute anonym: Alle Nutzer rechnen ohne Anmeldung, und die Historie ist global (neueste Einträge aller Nutzer gemeinsam). Für Multi-User-Betrieb werden Konten, Rollen und eine getrennte Historie je Nutzer eingeführt.

Dieses PDR hält die Produktentscheidung fest. Die technische Umsetzung steht in der Spezifikation [`docs/superpowers/specs/2026-12-15-auth-multiuser-design.md`](../superpowers/specs/2026-12-15-auth-multiuser-design.md) sowie in [ADR-009](../adr/ADR-009-lokale-session-auth-und-token-aussteller.md) und [ADR-010](../adr/ADR-010-session-store-postgresql.md).

## Entscheidung

1. **Rollen:** Es gibt zwei Rollen: `admin` und `user`. Startnutzer sind `admin`, `user1`, `user2` (Passwörter lokal, nicht versioniert).
2. **Per-User-Historie:** Ein Nutzer mit Rolle `user` sieht die neuesten 10 eigenen Einträge (neueste zuerst, `created_at DESC, id DESC`). Ein Nutzer sieht keine Einträge anderer Nutzer.
3. **Admin-Leseregel (Admin-Grace):** Ein Nutzer mit Rolle `admin` sieht in der Historie die Union der neuesten 10 Einträge je Nutzer, insgesamt höchstens 30 Zeilen. Diese Begrenzung gilt nur für die Anzeige, nicht für die Retention.
4. **Einzelabruf:** Der eigene Eintrag ist für den Eigentümer lesbar. Fremde `done`/`error`-Einträge sind nur für `admin` lesbar. Fremde `timeout`-Einträge sind auch für `admin` nicht lesbar. Jeder Fehlschlag (nicht vorhanden, fremd, verborgen) antwortet mit derselben `404`, ohne die Existenz offenzulegen. Die Prüfung erfolgt serverseitig.
5. **Rollenwechsel / Deaktivierung:** Rollenwechsel und Deaktivierung zerstören aktive Sessions des betroffenen Nutzers; eine Neuanmeldung ist erforderlich.
6. **Alt-Einträge (Migration):** Herrenlose Alt-Einträge ohne Eigentümer werden dem `admin` zugeordnet. Nichts wird gelöscht oder verborgen. Danach gelten die Anzeige- und Retention-Regeln.
7. **Retention:** Die Begrenzung „neueste 10“ gilt für die Anzeige pro `user`. Einträge von `admin` werden nicht automatisch getrimmt (Admin-Grace). Eine automatische Lösch-Retention für `user`-Einträge ist in Phase 1 bewusst **nicht** umgesetzt (entschieden mit Abschluss von TASK-27.3; der Code enthält keine automatische Löschung): Die Historie bleibt bis zu einer manuellen Löschung erhalten.
8. **Kontolöschung:** Wird ein Konto gelöscht (`DELETE /api/admin/users/{id}`), entfernt die Datenbank nur die `sessions` des Nutzers (`ON DELETE CASCADE` von `sessions` auf `users`). Die Berechnungshistorie überlebt: `calculations.owner_sub` ist ein TEXT-Eigentümer bewusst **ohne** Fremdschlüssel auf `users.id`, daher gibt es weder `CASCADE` noch `SET NULL` noch eine Anonymisierung; `owner_sub` bleibt unverändert, und `admin` liest die verwaisten Einträge weiterhin über die Historie. Belegt durch `tests/integration/test_db_history_lifetime.py`, beschrieben im Datenmodell von [`docs/auth.md`](../auth.md).

## Begründung

Die Regeln trennen eigene und fremde Daten eindeutig und verhindern Existenz-Leaks über Fehlercodes. Die Admin-Grace (Union der neuesten 10 je Nutzer, max. 30) gibt dem Admin Sicht über Nutzer hinweg, ohne die Anzeige unbegrenzt wachsen zu lassen. Die Zuordnung herrenloser Alt-Daten zu `admin` bewahrt bestehende Daten ohne stille Löschung.

## Alternativen

- **Globale Historie beibehalten:** Widerspricht Multi-User-Ziel und Datenschutz-Grundsatz der geringsten Sicht.
- **Admin sieht alles unbegrenzt:** Einfach, aber unbounded Anzeige/Last; verworfen zugunsten der 10-je-Nutzer/30-Grenze.
- **Fremdzugriff mit 403:** Würde Existenz fremder Einträge offenlegen; verworfen zugunsten einheitlicher 404.

## Konsequenzen

- **Positiv:** Klare, testbare Sichtbarkeitsregeln; keine Existenz-Offenbarung; bestehende Daten bleiben erhalten.
- **Negativ:** Admin-Historie ist auf 30 Zeilen begrenzt (kein vollständiges Audit-Log). Einträge von `admin` können unbegrenzt wachsen, da in Phase 1 bewusst keine Retention implementiert ist.
- **Risiko:** Fehlerhafte serverseitige Eigentümerprüfung würde Daten leaken; daher Unit-/Integrations-/E2E-Negativtests verpflichtend (Spezifikation Abschnitt 9).

## Referenzen

- TASK-27 (und Unteraufgaben 27.3, 27.6–27.10)
- [`docs/superpowers/specs/2026-12-15-auth-multiuser-design.md`](../superpowers/specs/2026-12-15-auth-multiuser-design.md)
- Schwesterprojekt Rust: `docs/pdr-0002-auth-rollen-und-per-user-historie.md`
- Schwesterprojekt Java: PDR-001 (Auth/Rollen/Per-User-Historie)
