# Vorlage für einen Analyse-Task

[README](../../README.md) → [docs/index.md](../index.md) →
**templates/analyse.md**

Ein Analyse-Task beginnt als Analyse; sein Ergebnis entscheidet, ob die Arbeit
in Subtasks zerlegt wird. Regeln zur Zerlegung stehen in
[Task-Management](../task-management.md).

## Felder und Titel

- **Titel:** `{{analyseziel}}` — ohne Ebenenpräfix.
- **CLI-Typ:** ein passender Typ aus
  [Task-Management](../task-management.md).
- **Auslöser:** {{neu-erkannte-arbeit-oder-ursache-nach-drei-erfolglosen-zerlegungen}}
- **Analysefrage:** {{konkrete-frage-die-die-analyse-beantwortet}}
- **Assignee:** `{{rolle}}`.
- **Meilenstein:** `{{meilenstein-kennung}}`, sofern zutreffend.

Neu erkannte Arbeit beginnt als Analyse-Task. Nach drei erfolglosen
Zerlegungsversuchen wird der blockierte Task `Blocked`; ein Analyse-Task
übernimmt die Ursache.

## Abnahmekriterien

- {{analysefrage-ist-beantwortet-und-ergebnis-im-task-dokumentiert}}
- {{nachfolgearbeit-oder-kein-weiterer-handlungsbedarf-ist-benannt}}
- {{falls-erforderlich-sind-subtasks-aus-dem-ergebnis-abgeleitet}}

Das Analyseergebnis bestimmt, ob und wie die Arbeit durch Subtasks ausgebaut
wird; nicht jede Analyse muss Subtasks erzeugen.

## CLI-Kommando

```bash
backlog task create "{{analyseziel}}" \
  --type {{cli-typ-aus-abschnitt-4}} \
  --description "{{auslöser-und-analysefrage}}" \
  --assignee {{rolle}} \
  --milestone {{meilenstein-kennung}} \
  --ref {{spezifikation-oder-quelle}} \
  --ac "{{analyseergebnis-ist-dokumentiert}}" \
  --ac "{{nachfolgearbeit-ist-benannt}}"
```

`--milestone` und `--ref` nur verwenden, wenn sie zutreffen.
