# Planung eines Meilensteins

[README](../../README.md) → [docs/index.md](../index.md) → **templates/planung.md**

Ausgefülltes Mini-Beispiel für die Zerlegung Meilenstein → Epic → Story → Task.
Die Regeln stehen in [Task-Management](../task-management.md).

Für einzelne Backlog-Einträge siehe die Vorlagen für
[Epic](epic.md), [Story](story.md) und [Task/Subtask](task.md); die
[Meilenstein-Vorlage](meilenstein.md) enthält Felder für Gate-Nachweise und
Abschluss.

## Ausgangslage

- Meilenstein: `M1` „{{meilenstein-ziel}}“
- Exit-Kriterium: {{messbares-ergebnis}}
- Spezifikation: [SPECS.md](../SPECS.md#4-funktionale-anforderungen)

## Zerlegung

| Ebene | Titel | Parent | Ergebnis |
| --- | --- | --- | --- |
| Epic | `[epic] {{epic-titel}}` | Meilenstein `M1` | {{epic-ergebnis}} |
| Story | `[story] {{story-titel}}` | `<epic-id>` | {{story-ergebnis}} |
| Task | `{{task-titel}}` | `<story-id>` | {{task-ergebnis}} |
| Subtask | `{{subtask-titel}}` | `<task-id>` | {{subtask-ergebnis}} |

## Kommandos in Reihenfolge

Eltern zuerst, Kinder danach: `--parent` braucht die ID des Parents.

```bash
# 1. Epic
backlog task create "[epic] {{epic-titel}}" --type task \
  --milestone M1 --assignee {{rolle}} \
  --ref docs/SPECS.md#4-funktionale-anforderungen \
  --ac "{{epic-abnahmekriterium}}"

# 2. Story unter dem Epic
backlog task create "[story] {{story-titel}}" --type task \
  --parent <epic-id> --milestone M1 --assignee {{rolle}} \
  --ref docs/SPECS.md#4-funktionale-anforderungen \
  --ac "{{story-abnahmekriterium}}"

# 3. Task unter der Story
backlog task create "{{task-titel}}" --type feature \
  --parent <story-id> --milestone M1 --assignee {{rolle}} \
  --dep <vorbedingung-id> \
  --ref docs/SPECS.md#4-funktionale-anforderungen \
  --doc docs/architecture.md \
  --ac "{{abnahmekriterium-1}}" \
  --ac "{{abnahmekriterium-2}}"

# 4. Subtask unter dem Task
backlog task create "{{subtask-titel}}" --type chore \
  --parent <task-id> --milestone M1 --assignee {{rolle}} \
  --ac "{{subtask-abnahmekriterium}}"
```

## Reihenfolge als Wellen

| Welle | Tasks | Schreibbereich |
| --- | --- | --- |
| 1 | `{{task-a}}`, `{{task-b}}` | `services/{{pfad-a}}`, `docs/` |
| 2 | `{{task-c}}` | `services/{{pfad-c}}` |

Welle 2 hängt über `--dep` von Welle 1 ab. Innerhalb einer Welle sind die
Schreibbereiche disjunkt, damit die Lanes parallel laufen können.

## Priorisierungs-Matrix

Themen werden vor der Zerlegung bewertet; höherer `Prio`-Wert zuerst einplanen.
`Aufwand` und `Risiko` stehen im Nenner, senken also den Wert.

| Thema | User Impact (1-5) | Strategischer Nutzen (1-5) | Aufwand (1-5) | Risiko (1-5) | Prio = (Impact × Nutzen) / (Aufwand × Risiko) |
| --- | --- | --- | --- | --- | --- |
| `{{thema-a}}` | {{impact-a}} | {{nutzen-a}} | {{aufwand-a}} | {{risiko-a}} | {{prio-a}} |
| `{{thema-b}}` | {{impact-b}} | {{nutzen-b}} | {{aufwand-b}} | {{risiko-b}} | {{prio-b}} |

Skalen: 1 = gering, 5 = hoch.

- `User Impact`: Nutzen für die Nutzenden des Ergebnisses.
- `Strategischer Nutzen`: Beitrag zum Meilenstein- und Projektziel.
- `Aufwand`: geschätzter Umsetzungs- und Abstimmungsaufwand.
- `Risiko`: technische, fachliche oder organisatorische Unsicherheit.

Die Reihenfolge der Wellen folgt der Priorisierung, soweit Abhängigkeiten
per `--dep` und disjunkte Schreibbereiche es zulassen.

## Planning-Gate

- [ ] jede Story hat mindestens einen Task
- [ ] jeder Task hat einen Assignee und erfüllt die Definition of Ready
- [ ] der Abhängigkeitsgraph ist azyklisch
- [ ] die Exit-Kriterien des Meilensteins sind formuliert

Erst danach wird `M1` auf `aktiv` gesetzt.
