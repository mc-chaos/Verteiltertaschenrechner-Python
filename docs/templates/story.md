# Vorlage für eine Story

[README](../../README.md) → [docs/index.md](../index.md) →
**templates/story.md**

Eine Story beschreibt ein nutzer- oder fachlich sichtbares Ergebnis innerhalb
eines Epics. Die verbindlichen Regeln stehen in
[Task-Management](../task-management.md).

## Feld und Titel

- **Titel:** `[story] {{story-titel}}`
- **CLI-Typ:** `task`
- **Parent-Epic:** `{{epic-task-id}}`, gesetzt mit `--parent`.
- **Meilenstein:** `{{meilenstein-kennung}}`; jede Arbeit gehört genau einem
  Meilenstein und erhält `--milestone`.
- **Pflichtangaben:** Beschreibung (`-d`), `--parent`, `--milestone`,
  `--assignee`, `--ref` für Spezifikation und Quellen sowie mindestens ein
  einzeln prüfbares `--ac`.

## Beschreibungstext

### Nutzen und Ergebnis

{{nutzer-oder-fachlicher-bedarf-und-ergebnis}}

### Abnahmekriterien

- {{einzeln-prüfbares-story-kriterium-1}}
- {{einzeln-prüfbares-story-kriterium-2}}

### Definition of Ready

- Nutzer- oder Fachnutzen und prüfbare Abnahmekriterien sind beschrieben.
- Abhängigkeiten und das zugehörige Epic sind benannt.

### Definition of Done

- Alle zugeordneten Tasks sind `Done` oder `Cancelled`.
- Die Story-Kriterien sind nachgewiesen.

Keine Kommas in `--ac`-Werten verwenden. Details zu Hierarchie und Status
stehen in [Task-Management](../task-management.md).

## CLI-Kommando

```bash
backlog task create "[story] {{story-titel}}" \
  --type task \
  --description "{{story-nutzen-und-kontext}}" \
  --parent {{epic-task-id}} \
  --milestone {{meilenstein-kennung}} \
  --assignee {{rolle}} \
  --ref docs/SPECS.md#4-funktionale-anforderungen \
  --ac "{{story-abnahmekriterium-1}}" \
  --ac "{{story-abnahmekriterium-2}}"
```
