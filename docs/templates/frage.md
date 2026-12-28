# Vorlage für eine Frage an den Menschen

[README](../../README.md) → [docs/index.md](../index.md) →
**templates/frage.md**

Jede Frage, Entscheidung oder Ausnahme an den Menschen wird zusätzlich zum
Chat als Backlog-Task erfasst. Regeln dazu stehen in
[Task-Management](../task-management.md) und die ID-Konvention in
[AGENTS.md](../../AGENTS.md).

## Felder und Titel

- **Titel:** `[{{frage-id}}] {{frage-titel}}`, zum Beispiel
  `[Q1] {{frage-titel}}`, `[E1] {{frage-titel}}` oder
  `[A1] {{frage-titel}}`.
- **Assignee:** `Mensch`.
- **CLI-Typ:** ein in [Task-Management](../task-management.md) akzeptierter
  Typ.
- **Frage und Kontext:** {{vollständige-frage-und-entscheidungskontext}}

Die Typpräfixe kennzeichnen die Frage-ID: `Q` für Fragen, `E` für
Entscheidungen und `A` für Ausnahmen. IDs werden innerhalb der Sitzung
fortlaufend vergeben und nicht wiederverwendet.

## Abnahmekriterien

- {{frage-ist-dem-menschen-zur-beantwortung-vorgelegt}}
- {{antwort-ist-im-task-vermerkt}}
- {{task-ist-nach-der-antwort-geschlossen}}

## Ablauf

1. Task mit der eindeutigen ID im Titel anlegen und `Mensch` zuweisen.
2. Die Antwort im Task vermerken.
3. Den Task nach der Antwort schließen.

Solange das Backlog noch nicht initialisiert ist, gilt die Pre-Projekt-Ausnahme
aus [Task-Management](../task-management.md).

## CLI-Kommando

```bash
backlog task create "[{{frage-id}}] {{frage-titel}}" \
  --type {{cli-typ-aus-abschnitt-4}} \
  --assignee Mensch \
  --description "{{frage-und-kontext}}" \
  --ac "{{antwort-ist-im-task-vermerkt}}" \
  --ac "{{task-ist-nach-der-antwort-geschlossen}}"
```
