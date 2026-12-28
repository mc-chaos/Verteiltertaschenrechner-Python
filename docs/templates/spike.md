# Vorlage für einen Spike

[README](../../README.md) → [docs/index.md](../index.md) →
**templates/spike.md**

Ein Spike ist ein zeitbegrenzter Task mit einem Erkenntnisziel. Die
verbindlichen Statusregeln stehen in
[Task-Management](../task-management.md#status).

## Felder und Erkenntnisziel

- **Titel:** `{{erkenntnisziel}}` — ohne Ebenenpräfix.
- **CLI-Typ:** `spike`.
- **Ausgangsfrage:** {{konkrete-frage-die-der-spike-beantwortet}}
- **Zeitbox:** {{zeitbox}}
- **Ergebnis:** {{erwartete-erkenntnis-oder-entscheidung}}
- **Assignee:** `{{rolle}}`.
- **Meilenstein:** `{{meilenstein-kennung}}`, sofern zutreffend.

Die Zeitbox und das Erkenntnisziel gehören in Beschreibung und Kriterien. Eine
eigene CLI-Option für die Zeitbox ist hier nicht festgelegt.

## Abnahmekriterien

- {{ausgangsfrage-ist-beantwortet-oder-das-ausbleiben-einer-brauchbaren-antwort-ist-dokumentiert}}
- {{entscheidung-ist-im-record-oder-task-festgehalten}}
- {{kurzbericht-mit-erkenntnissen-und-nachweisen-ist-im-task-oder-verlinkt}}

Spike-Code wird nicht gemerged; er wird verworfen oder neu geschrieben. Die
Regel und das Ergebnisformat (Decision plus Kurzbericht) stehen auch in
[Projektstart, Abschnitt 3](../project-start.md#3-spikes).

## Status und Abschluss

Ein Spike endet immer mit `Done` oder `Cancelled`; er bleibt nicht offen:

- **`Done`:** Die Ausgangsfrage ist beantwortet und die Decision ist in einem
  Record oder im Task festgehalten.
- **`Cancelled`:** Es gibt keine brauchbare Antwort, die Zeitbox wurde
  überschritten oder die Frage ist überholt.

## CLI-Kommando

```bash
backlog task create "{{erkenntnisziel}}" \
  --type spike \
  --description "{{ausgangsfrage-zeitbox-und-erkenntnisziel}}" \
  --assignee {{rolle}} \
  --milestone {{meilenstein-kennung}} \
  --ref {{spezifikation-oder-quelle}} \
  --ac "{{ausgangsfrage-und-ergebnis-sind-nachvollziehbar}}" \
  --ac "{{decision-ist-festgehalten}}"
```

`--milestone` und `--ref` nur verwenden, wenn sie zutreffen. Die Status- und
Abbruchregeln stehen in
[Task-Management](../task-management.md#status).
