# Meilenstein-Struktur

[README](../../README.md) → [docs/index.md](../index.md) →
**templates/meilensteine.md**

## Zweck und Verbindlichkeit

Diese Vorlage ist eine **orientierende Baseline** für die Meilenstein-Struktur
eines Projekts. Sie fasst Gemeinsamkeiten mehrerer ausgewerteter Projekte
zusammen und sorgt dafür, dass jeder Meilenstein ein Backlog-Datensatz ist und
jede Arbeit genau einem Meilenstein hängt.

Der Mensch kann Meilensteine streichen oder umbenennen, aber **nur
ausdrücklich**. Stilles Weglassen ist nicht erlaubt; es gilt die vereinbarte
Struktur. Die Regeln zum Anlegen und Abschließen stehen in
[Task-Management](../task-management.md).

Eine ausfüllbare Vorlage für Ziel, Planning-Gate und Abschluss bietet
[meilenstein.md](meilenstein.md); Einzelvorlagen für die Backlog-Kinder stehen
in [epic.md](epic.md), [story.md](story.md),
[task.md](task.md) und [decision.md](decision.md).

## Meilenstein-Folge

| Kennung | Name | Ziel |
| --- | --- | --- |
| M-1 | Pre-Start (Phase) | Interview, Skills, Repo-Setup |
| M0 | Skeleton & Bootstrap | Repo, Hooks, Backlog, LSP |
| M1 | Walking Skeleton | eine Funktion end-to-end |
| M2 | Domain-Kern | Fachliches Modell und Regeln |
| M3 | Services | Anwendungsdienste und Schnittstellen |
| M4 | Infrastruktur & Observability | Betrieb, Logs, Metriken, Traces |
| M5 | Acceptance & E2E | Abnahme-Matrix und E2E-Tests |
| M6 | Dokumentation | Projekt-Doku vollständig und aktuell |
| M7 | CI & Release | Pipeline, Version, Release |
| M8 | Auth & Security | nur bei Authentifizierung |
| M9 | Human Acceptance | Abnahme durch den Menschen |
| Mx | Direktive | ein Meilenstein je Direktive, am Ende |

## M-1 Pre-Start

M-1 ist eine **Phase und kein Backlog-Meilenstein**: Vor dem Startschuss
existiert kein Backlog, es gilt die Pre-Projekt-Ausnahme. Inhalte:

- Pre-Start-Interview mit dem Menschen (Fragen zu Runtime, Werkzeugen,
  Testpfaden, Skills, Repository-Sichtbarkeit; siehe
  [Projektstart](../project-start.md)).
- Installation der programmier-, framework- und technologiespezifischen
  Skills für die Rollen des Projekts.
- Repo-Setup (GitHub-Repository, Branch Protection, Topics).

Ergebnisse der Phase:

- ADR/PDR aus dem Interview.
- `docs/PROJECT.md` mit der Technologietabelle.
- `docs/SPECS.md` mit den Anforderungen und Annahmen.

## M0 Skeleton & Bootstrap

- Repo-Grundgerüst, Hooks installiert, Backlog initialisiert
  (`backlog init`), LSP projektlokal eingerichtet.
- Die **ADR/PDR aus dem Pre-Start-Interview** werden angelegt, indiziert und
  aus den betroffenen Dokumenten verlinkt.
- Exit-Kriterium: `scripts/doctor.sh` ist grün.

## M1 Walking Skeleton

- Eine Funktion end-to-end durch alle geplanten Komponenten.
- Compose-Stack für lokale Abhängigkeiten.
- Erster E2E-Test, der den Durchstich abnimmt.
- Erst danach Breite und Tiefe ausbauen.

## M2 bis M9 und Mx

- **M2 Domain-Kern:** fachliches Modell, Regeln, Validierung.
- **M3 Services:** Anwendungsdienste, Schnittstellen, Persistenz.
- **M4 Infrastruktur & Observability:** Betrieb, Logs, Metriken, Traces.
- **M5 Acceptance & E2E:** Abnahme-Matrix und E2E-Tests (Regel unten).
- **M6 Dokumentation:** Projekt-Doku vollständig, aktuell und vernetzt.
- **M7 CI & Release:** Pipeline, Versionierung (SemVer), Release.
- **M8 Auth & Security:** nur wenn das Projekt Authentifizierung hat; sonst
  ausdrücklich streichen.
- **M9 Human Acceptance:** Abnahme durch den Menschen, danach Abschluss.
- **Mx Direktive:** ein eigener Meilenstein je Direktive, immer am Ende.

### M5-Regel

- Für jeden ADR/PDR existiert mindestens ein E2E-Test.
- Die E2E-Matrix deckt jede oberflächenrelevante Funktion **positiv**,
  **negativ** und **funktionsübergreifend** ab.

## Pflicht-Epics je Meilenstein

Jeder Meilenstein enthält mindestens diese Epics:

- **Umsetzung** der geplanten Funktion.
- **Tests:** E2E, Observability und Doku-Tests.
- **Dokumentation:** betroffene `docs/*.md`, `README.md`, `CHANGELOG.md`.
- **Review/Härtung:** Review-Befunde, Security, Robustheit.
- **Projektspezifische Komponenten-Epics:** je Komponente ein Epic, wenn das
  Projekt mehrere hat.

## Harte Regeln

- **Jeder Meilenstein ist ein Backlog-Datensatz**, keine Konvention über
  Task-Titel. Ein Meilenstein-Name im Titel ersetzt keinen Datensatz.
- **Jede Arbeit hängt an genau einem Meilenstein.**
- **Jedes Epic ist ein `[epic]`-Task mit `--milestone`.**
- **Kinder hängen über `--parent`** an ihrem Epic, ihrer Story oder ihrem
  Task.
- **Planning-Gate vor `aktiv`:** Der Meilenstein wird erst aktiv, wenn das
  Planning-Gate nach [Task-Management](../task-management.md) durchlaufen ist
  und der Marker `Planning-Gate: PASS` im Meilenstein-Task steht.
- **Task vor Start auf `In Progress`** mit Assignee und Plan.
- **Technisch geprüft:** Die vorhandenen Hooks prüfen Commit-Format,
  Rollen-Schreibhoheit, Qualität und `main`-Schutz. Eine automatische Prüfung
  der Einzel-Aktiv-Regel und der Meilenstein-Zuordnung ist noch nicht
  eingerichtet (`scripts/backlog-hygiene.sh` fehlt; TASK-49).

## Prüfstellen für Entscheidungen

- **Judge-Gate je `[decision]`-Task:** `--doc` zeigt auf den ADR/PDR, und der
  Record nennt die Task-ID.
- **Meilenstein-Abschluss:** alle `[decision]`-Tasks sind `Done` und alle
  Records `accepted`.
- **Dokumentations-Tests:** jeder Record existiert, ist im Index eingetragen
  und aktuell.

## Anti-Muster

- Meilenstein nur als Task-Titel statt als Backlog-Datensatz.
- Epics ohne Meilenstein.
- Tasks ohne Meilenstein-Zuordnung.
- Hierarchie je Meilenstein anders genutzt (mal Epic → Story → Task, mal
  flach).

## Kommando-Beispiel

Eltern zuerst, Kinder danach: `--parent` braucht die ID des Parents. Den
ersten Aufruf mit einem neuen `--milestone` legt Backlog als
Meilenstein-Datensatz an; die vergebenen IDs zeigt
`backlog milestone list --plain`.

```bash
# 1. Epic im Meilenstein
backlog task create "[epic] Umsetzung {{komponente}}" --type task \
  --milestone M1 --assignee {{rolle}} \
  --ref docs/SPECS.md --ac "{{epic-abnahmekriterium}}"

# 2. Story unter dem Epic
backlog task create "[story] {{story-titel}}" --type task \
  --parent <epic-id> --milestone M1 --assignee {{rolle}} \
  --ac "{{story-abnahmekriterium}}"

# 3. Task unter der Story
backlog task create "{{task-titel}}" --type feature \
  --parent <story-id> --milestone M1 --assignee {{rolle}} \
  --doc docs/architecture.md \
  --ac "{{abnahmekriterium-1}}" --ac "{{abnahmekriterium-2}}"
```
