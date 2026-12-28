# Meilenstein-Abschluss (Post-Finish)

[README](../README.md) → [docs/index.md](index.md) → **post-finish.md**

Dieses Dokument ist die Anweisungs-Vorlage für den Abschluss eines
Meilensteins. Es beschreibt, wann der Lauf startet, mit welchem Preset er
arbeitet, wie seine Tasks aufgebaut sind und wie Befunde behandelt werden.

## 1. Zweck

Nachdem alle Tasks eines Meilensteins geschlossen sind (Done oder
Cancelled), die Metriken erfasst und die Retro durchgeführt ist, wird der
Stand neu bewertet. Der Lauf prüft Architektur,
Sicherheits-Einstellungen, Dokumentation, Threat-Model, Observability,
DB-Design und API-Design und schlägt Vereinfachungen und Beschleunigungen
vor.

Ziel ist eine echte Neubewertung, nicht die Bestätigung der Annahmen aus
der Entwicklung. Ein Lauf, der nur bestätigt, was gebaut wurde, hat seinen
Zweck verfehlt.

## 2. Geltung

- Der Lauf gilt erst ab Meilenstein M2. M1 (Walking Skeleton) ist eine
  dünne erste Stufe und hat keinen Abschlusslauf. Hinweis zum Projektstand:
  Dieses Projekt hat Milestone 1 (`v0.1.0`) und den Auth-Meilenstein bereits
  abgenommen; das Dokument beschreibt den Abschlusslauf als Prozessreferenz.
- Der Lauf startet **automatisch**, sobald der Orchestrator den
  Meilenstein als abgeschlossen sieht. Der Mensch gibt ihn nicht frei.
- Ein Meilenstein gilt nach
  [project-start.md](project-start.md#2-meilensteine) als abgeschlossen,
  wenn alle Tasks abgeschlossen, die Nachweise verlinkt, die Metriken
  erfasst und die Retro durchgeführt sind.

## 3. Eigenes Preset

Der Abschlusslauf nutzt ein **anderes Agenten-Preset** als die
Entwicklung, zum Beispiel `opencode-test` statt des Entwicklungs-Presets
(`opencode-go` oder `free`). Das verwendete Preset je Phase wird im
Ergebnis festgehalten.

Der Grund ist der Bestätigungsfehler: Prüfen dieselben Modelle und Rollen,
die den Code geschrieben haben, ihr eigenes Werk, bestätigen sie eher die
Entwicklungsannahmen. Andere Modelle und Rollen erzwingen eine zweite,
unabhängige Sicht.

## 4. Anweisungs-Vorlage

Der folgende Block ist der Auftrag an die Abschlussrunde. Er wird
wortgetreu übergeben; `<meilenstein>` wird durch die Meilenstein-Kennung
ersetzt (z. B. `M2`).

```text
Führe den Meilenstein-Abschluss für M<Zahl> durch. Validiere
Architektur, Sicherheits-Einstellungen, Dokumentation, Threat-Model,
Observability, DB-Design und API-Design und schlage Vereinfachungen und
Beschleunigungen vor, ohne einzelne Services zu verlieren (Services
werden nicht zusammengelegt oder entfernt). Lege für jeden Punkt einen
gleichrangigen Haupt-Task ([epic]) an und zerlege ihn in Sub- und
SubSub-Tasks nach den Vorgaben zur möglichst kleinteiligen
Task-Erstellung (task-management.md). Arbeite alle
Epics inklusive Stories und Tasks vollständig autonom ab. Bei Fragen
stelle per Bus eine Frage an alle (Council) und folge dem
Mehrheits-Votum. Der Workroot kennt die genauen Vorgaben und das
Vorgehen.
```

## 5. Task-Struktur

Es entstehen acht gleichrangige Haupt-Tasks ohne gemeinsame Wurzel. Jeder
trägt `[epic]` im Titel; darunter liegen `[story]`, dann Tasks und
Subtasks. Die Verknüpfung `--parent` trägt die Hierarchie, wie in
[task-management.md](task-management.md) beschrieben. Jeder Leaf erfüllt die
Definition of Ready aus dem Template-Prozess; die Hierarchie-Regeln sind in
diesem Projekt noch nicht in `task-management.md` übernommen (TASK-51).

| Punkt | Zuständige Rolle | Erwarteter Nachweis |
| --- | --- | --- |
| Architektur | `oracle` (+ `explorer`) | Bewertung, Soll-Skizze, ADR-Entwurf |
| Sicherheits-Einstellungen | `paladin` (+ `warden`) | Prüfbericht, Konfigurationsdiff |
| Dokumentation | `chronicler` | Lückenliste, aktualisierte Docs |
| Threat-Model | `paladin` (+ `skeptic`) | aktualisiertes Threat-Model |
| Observability | `warden` + `oracle` | Metrik- und Trace-Befund |
| DB-Design | `oracle` | Schema-Bewertung, Migrationsvorschlag |
| API-Design | `oracle` | API-Bewertung, Vertragsentwurf |
| Vereinfachung/Beschleunigung | `oracle` | Vorschlagsliste mit Aufwand und Nutzen |

## 6. Autonomie und Council

- Die Abschlussrunde arbeitet alle Epics vollständig autonom ab,
  einschließlich Stories und Tasks.
- Fragen stellt sie per `bus_send` an `"*"` nach
  [AGENTS.md](../AGENTS.md) (Stichpunkt „Council“); die Bus-Mechanik steht in
  [communication.md](communication.md).
- Die Auswertung folgt der Mehrheit der fristgerecht eingegangenen
  Voten. Bei Gleichstand oder 0 Voten entscheidet der Mensch.
- Der Workroot ist Teilnehmer und kennt das Vorgehen.

## 7. Befunde und Abschluss

Jeder Befund wird einer Klasse zugeordnet:

| Klasse | Bedeutung | Folge |
| --- | --- | --- |
| Blocker | verhindert den sicheren oder korrekten Betrieb | Nachtrag-Task im Backlog (Pflicht) |
| Verbesserung | behebbare Schwäche ohne akuten Zwang | normaler Task |
| Idee | mögliche Vereinfachung oder Beschleunigung | normaler Task, nachrangig |

Nur Blocker sind verpflichtend. Da der Meilenstein bereits abgeschlossen
ist, wird ein Blocker als **Nachtrag-Task** im Backlog angelegt statt den
Meilenstein wieder zu öffnen. Nicht-Blocker werden als normale Tasks
festgehalten, blockieren aber nicht.

Jede Entscheidung aus dem Lauf wird als **ADR** dokumentiert und mit einem
**Backlog-Task** verknüpft: ADR plus Backlog-Task. Der ADR nennt die
auslösende Task-ID, der Task verweist per `--doc` auf den ADR (siehe
[task-management.md](task-management.md)).

## 8. Abgrenzung

Die allgemeine Definition of Done in
[AGENTS.md](../AGENTS.md) bleibt unverändert.
Post-Finish ist eine zusätzliche Ebene pro Meilenstein, kein Ersatz für
den normalen Task-Ablauf.
