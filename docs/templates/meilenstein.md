# Vorlage für einen Meilenstein

[README](../../README.md) → [docs/index.md](../index.md) →
**templates/meilenstein.md**

Diese Vorlage hält Ziel, Gate-Nachweise und Abschluss eines Meilensteins fest.
Die verbindlichen Regeln stehen in
[Task-Management](../task-management.md).
Die Meilenstein-Tabelle wird in [docs/PROJECT.md](../PROJECT.md) gepflegt.

## Felder und Titel

- **Kennung:** `{{M1-oder-M1.1}}`
- **Titel:** `{{meilenstein-titel}}`
- **Status:** `geplant` / `aktiv` / `abgeschlossen` / `abgebrochen`
- **Zieltermin:** `{{JJJJ-MM-TT}}` oder `{{offen}}`

Die Kennung folgt `M<Zahl>` oder `M<Zahl>.<Zahl>`. Der in der CLI verwendete
Name wird beim Anlegen in der Meilenstein-Tabelle von
[docs/PROJECT.md](../PROJECT.md) mit Kennung, Ziel und Status nachgeführt.

## Beschreibungstext

### Ziel

{{messbares-meilenstein-ergebnis}}

### Exit-Kriterien

- [ ] {{prüfbares-exit-kriterium-1}}
- [ ] {{prüfbares-exit-kriterium-2}}

### Pflicht-Epics

- [ ] `[epic] {{umsetzungs-epic}}`
- [ ] `[epic] {{test-epic}}`
- [ ] `[epic] {{dokumentations-epic}}`
- [ ] `[epic] {{review-und-härtungs-epic}}`
- [ ] {{projektspezifische-komponenten-epics-oder-keine}}

Jede Arbeit gehört genau einem Meilenstein. Epics erhalten `--milestone`;
Kinder werden über `--parent` verknüpft. Siehe die
[Meilenstein-Struktur](meilensteine.md).

### Planning-Gate vor Status `aktiv`

Jeden Punkt nachweisbar abhaken; Beleg und Ergebnis stehen im Meilenstein-Task
oder in einem verlinkten Planungsnachweis.

- [ ] Jede Story hat mindestens einen Task. **Nachweis:** {{beleg}}
- [ ] Jeder Task erfüllt die Definition of Ready und hat einen Assignee.
  **Nachweis:** {{beleg}}
- [ ] Der Abhängigkeitsgraph ist azyklisch. **Nachweis:** {{beleg}}
- [ ] Für jede Ebene sind Exit-Kriterien formuliert. **Nachweis:** {{beleg}}

Nur nach vollständiger Prüfung den Marker `Planning-Gate: PASS` im Kommentar
oder in der Notiz des Meilenstein-Tasks festhalten. Ohne Marker wird der
Meilenstein nicht `aktiv`.

### Abschluss

- **Metriken:** {{ergebnis-und-messwerte}}
- **Retro:** {{lernpunkte-und-folgemassnahmen}}
- **Gate-Nachweise:** {{links-oder-pfade-zu-nachweisen}}
- **Abschlussbeleg:** {{task-kommentar-oder-dokument}}

Ein Meilenstein ist abgeschlossen, wenn alle zugeordneten Epics, Stories und
Tasks `Done` sind, Gate-Nachweise verlinkt, Metriken erfasst und die Retro
dokumentiert sind. Die vollständigen Status- und Abschlussregeln stehen in
[Task-Management](../task-management.md).

## Kommando

```bash
backlog milestone add --description "{{meilenstein-ziel}}" \
  --due-date "{{JJJJ-MM-TT}}" "{{meilenstein-titel}}"
backlog milestone list --plain
```

Nach dem Anlegen die vergebene Kennung mit `backlog milestone list --plain`
ablesen und die Meilenstein-Tabelle in `docs/PROJECT.md` aktualisieren.
