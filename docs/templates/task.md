# Vorlage für einen Task

[README](../../README.md) → [docs/index.md](../index.md) →
**templates/task.md**

Ein Task liefert ein eigenständig prüfbares Ergebnis für eine Story oder
direkt für ein Epic. Die verbindlichen Regeln stehen in
[Task-Management](../task-management.md).

## Felder und Titel

- **Titel:** `{{task-titel}}` — ohne Ebenenpräfix.
- **CLI-Typ:** `bug`, `feature`, `enhancement`, `task`, `chore`, `docs` oder
  `spike`.
- **Parent:** `{{story-oder-epic-task-id}}`, gesetzt mit `--parent`. Bei einem
  Subtask ist der Parent die Task-ID des übergeordneten Tasks.
- **Meilenstein:** `{{meilenstein-kennung}}`, gesetzt mit `--milestone`.
- **Abhängigkeiten:** je Vorbedingung eine `--dep {{task-id}}`-Angabe.
- **Referenzen:** `--ref` verweist auf die Spezifikation und relevante Quellen;
  `--doc` verweist auf zugehörige Dokumentation, sofern vorhanden.
- **Abnahmekriterien:** je einzeln prüfbarem Kriterium eine `--ac`-Angabe;
  keine Kommas innerhalb eines Werts.
- **Plan:** `--plan` beschreibt bei Arbeitsbeginn Vorgehen und Risiken. Bei
  `backlog task create` ist `--plan` nur bei aktivem Status zulässig.
- **Zusätzliche Definition of Done:** `--dod`, falls projektspezifische
  Abschlussbedingungen nötig sind.

### Sonderformen

Subtasks verwenden dieselbe Vorlage ohne Präfix. Sie folgen denselben
Pflichtfeld-, Meilenstein- und Abhängigkeitsregeln wie Tasks.

- Eigene Task-Vorlagen: [Spike](spike.md), [Analyse-Task](analyse.md),
  [Release-Task](release.md) und [Frage an den Menschen](frage.md).
- Für Entscheidungstasks gilt [decision.md](decision.md).
- [feature.md](feature.md), [bug.md](bug.md) und [refactor.md](refactor.md)
  bleiben inhaltliche Muster für die jeweilige Arbeit, keine Ebenen- oder
  Sonderformen.

### Abhängigkeiten und Wellen

Vorbedingungs-Tasks werden mit `--dep` verknüpft. Tasks derselben Welle können
parallel laufen, wenn ihre Schreibbereiche disjunkt sind. Ein Task mit einer
Abhängigkeit gehört in eine spätere Welle; der Abhängigkeitsgraph muss azyklisch
sein. Details stehen in [Task-Management](../task-management.md).

## Beschreibungstext

### Ergebnis und Kontext

{{ein-eigenständig-prüfbares-ergebnis-und-kontext}}

### Schreibbereich

{{betroffene-pfade}}

### Definition of Ready

- Ergebnis ist in einem Satz beschreibbar.
- Abnahmekriterien sind einzeln prüfbar und enthalten keine Oder-Bedingungen.
- Genau eine ausführende Rolle und ein Schreibbereich sind benannt.
- Die Arbeit ist in einer Session abschließbar.
- Abhängigkeiten sind benannt und erledigt oder als Vorbedingung markiert.
- Testart und Nachweis sind benannt.
- Es gibt keine offene Frage, die nur der Mensch beantworten kann.
- Die Spezifikation steht in `docs/SPECS.md` und ist über `--ref` genannt;
  bei Verhaltensänderungen liegt das Spec-Delta vor. Bei einem reinen
  Refactoring ist begründet, warum keine Spezifizierung nötig ist.

### Definition of Done

- Abnahmekriterien sind erfüllt.
- Tests und Nachweise liegen vor und die Änderungen sind geprüft.
- Der Pull Request ist gemerged und der Backlog-Status ist `Done`.

Details und Regeln zum Zerlegen stehen in
[Task-Management](../task-management.md).

## CLI-Kommando

```bash
backlog task create "{{task-titel}}" \
  --type {{cli-typ}} \
  --description "{{ergebnis-und-kontext}}" \
  --assignee {{rolle}} \
  --milestone {{meilenstein-kennung}} \
  --parent {{story-oder-epic-task-id}} \
  --dep {{vorbedingung-task-id}} \
  --ref docs/SPECS.md#4-funktionale-anforderungen \
  --doc {{dokumentationspfad}} \
  --ac "{{abnahmekriterium-1}}" \
  --ac "{{abnahmekriterium-2}}" \
  --dod "{{zusätzliche-projektspezifische-abschlussbedingung}}"
```

Das Beispiel zeigt optionale Felder zur Orientierung. `--dep`, `--doc` und
`--dod` nur verwenden, wenn die jeweilige Information zutrifft. `--plan` kann
beim Anlegen nur bei aktivem Status mitgegeben werden; andernfalls beim
Arbeitsbeginn ergänzen.
