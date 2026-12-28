# Vorlage für einen Entscheidungstask

[README](../../README.md) → [docs/index.md](../index.md) →
**templates/decision.md**

Ein Entscheidungstask verfolgt eine Architektur- oder Produktentscheidung.
Die verbindlichen Regeln stehen in
[Task-Management](../task-management.md), [ADR-Index](../adr/index.md) und
[PDR-Index](../pdr/index.md).

## Felder und Titel

- **Titel:** `[decision] {{entscheidungs-titel}}`
- **CLI-Typ:** `task`
- **Dokument:** Pflichtfeld `--doc`, zeigt auf genau einen Record:
  `docs/adr/ADR-NNN-{{kurztitel}}.md` oder
  `docs/pdr/PDR-NNN-{{kurztitel}}.md`.
- **Meilenstein:** `{{meilenstein-kennung}}`, gesetzt mit `--milestone`.
- **Pflichtangaben:** Beschreibung (`-d`), `--assignee`, `--ref` auf
  Spezifikation und Quellen sowie einzeln prüfbare `--ac`-Kriterien.

Der ADR oder PDR nennt die auslösende Task-ID im Feld „Auslösender Task“.
`--doc` ist erforderlich; Details zu Aufbau, Status und Index stehen in der
[ADR-Vorlage](adr.md), der [PDR-Vorlage](pdr.md) und den jeweiligen
Prozessdokumenten.

## Beschreibungstext

### Entscheidungsfrage und Kontext

{{frage-rahmenbedingungen-und-betroffener-bereich}}

### Abnahmekriterien

- {{entscheidung-und-record-sind-nachvollziehbar}}
- {{record-nennt-die-task-id-und-ist-im-index-verlinkt}}

### Definition of Ready

- Die Entscheidungsfrage und ihr Kontext sind beschrieben.
- Der zugehörige ADR- oder PDR-Pfad ist festgelegt.
- Spezifikation und Quellen sind über `--ref` verlinkt.

### Definition of Done

- Der verknüpfte Record hat den Status `accepted` oder die Ablehnung ist darin
  begründet festgehalten.
- Der Record nennt die Task-ID zurück und ist im zuständigen Index gepflegt.

## CLI-Kommando

```bash
backlog task create "[decision] {{entscheidungs-titel}}" \
  --type task \
  --description "{{entscheidungsfrage-und-kontext}}" \
  --assignee {{rolle}} \
  --milestone {{meilenstein-kennung}} \
  --doc docs/adr/ADR-NNN-{{kurztitel}}.md \
  --ref docs/SPECS.md#4-funktionale-anforderungen \
  --ac "{{entscheidung-und-record-nachvollziehbar}}" \
  --ac "{{record-nennt-task-id-und-ist-im-index}}"
```
