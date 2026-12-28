# Vorlage für Architecture Decision Records

Diese Vorlage ist die einzige ausfüllbare ADR-Vorlage. Namenskonvention,
Statuswerte, Index und Prozess stehen in [docs/adr/index.md](../adr/index.md).
Eine neue ADR-Datei erhält den Namen `ADR-NNN-{{kurztitel}}.md`; Nummer und
Kurztitel werden gemäß dieser Konvention eingesetzt.

Die Statuswerte folgen dem Projektformat in `docs/adr/index.md`:
`Vorgeschlagen`, `Akzeptiert`, `Abgelöst`, `Verworfen`; sie bleiben in dieser
Schreibweise.
Ersetze alle übrigen Platzhalter durch verifizierte Angaben. Entferne
optionale Abschnitte, die nicht benötigt werden. Zusätzliche Unterabschnitte
sind zulässig, wenn sie die Entscheidung verständlicher machen.

```markdown
# ADR-NNN: {{titel}}

- **Status:** `Vorgeschlagen`
- **Datum:** {{JJJJ-MM-TT}}
- **Autor:** {{name-oder-rolle}}
- **Auslösender Task:** `{{task-id}}`
- **Ersetzt durch:** [ADR-NNN: {{titel}}](ADR-NNN-{{kurztitel}}.md)

## Kontext

{{problem-rahmenbedingungen-und-entscheidungsfrage}}

## Entscheidung

{{getroffene-entscheidung}}

### {{optionaler-unterabschnitt}}

{{details-oder-einzelentscheidung}}

## Begründung

{{warum-die-entscheidung-den-kontext-und-die-anforderungen-erfüllt}}

## Konsequenzen

- **Positiv:** {{positive-auswirkungen}}
- **Negativ:** {{negative-auswirkungen-oder-keine}}
- **Risiken:** {{risiken-und-umgang-damit-oder-keine}}

## Alternativen

- **{{alternative}}:** verworfen, weil {{begründung}}.

## Referenzen

- {{dokument-oder-nachweis}}

## Nachtrag (optional)

### {{JJJJ-MM-TT}} — {{kurzer-titel}} (Task `{{task-id}}`)

{{ergänzung-und-begründung; ursprüngliche-entscheidung-bleibt-unverändert}}
```

## Pflege nach der Annahme

ADRs halten den Entscheidungsverlauf fest. Eine spätere Änderung wird als
neuer ADR dokumentiert; der frühere Record bleibt bestehen und erhält bei
Ablösung den Status `Abgelöst` sowie einen Link auf den Nachfolger.
Die Zeile „Ersetzt durch“ ist nur bei diesem Status zu verwenden; sonst wird
sie entfernt.
Ergänzende Erläuterungen oder begrenzte Präzisierungen kommen als datierter,
Task-verknüpfter Nachtrag ans Ende des Records. Ein Nachtrag ändert weder
rückwirkend die ursprüngliche Entscheidung noch automatisch deren Status.
Füge nur die Unterabschnitte ein, die für die konkrete Entscheidung
erforderlich sind.
