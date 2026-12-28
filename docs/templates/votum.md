# Votum: {{gate}}

## Kopf

- **Task-ID:** `{{task-id}}`
- **Prüfer:** `{{agent}}` (Rolle `{{rolle}}`)
- **Datum:** {{datum}}
- **Ergebnis:** `{{pass|fail|fail-mit-Auflagen}}`

## Abnahmekriterien

| Kriterium | Erfüllt | Beleg |
|-----------|---------|-------|
| {{kriterium-1}} | {{ja/nein}} | {{beleg-1}} |
| {{kriterium-2}} | {{ja/nein}} | {{beleg-2}} |

Ein Beleg ist `Datei:Zeile`, ein Kommando mit Ausgabe oder ein benanntes
Artefakt. „Erfüllt" ist nur `ja`, wenn der Beleg das Kriterium direkt zeigt;
`läuft` ist kein Beleg.

## Befunde

- **{{F1}}:** {{befund}} — Beleg: {{datei:zeile, kommando mit ausgabe oder
  artefakt}}.

## Offene Auflagen

Jede Auflage ist einzeln prüfbar; sie ist erfüllt, wenn ihr Beleg vorliegt.

- [ ] {{auflage-1}}: erfüllt, wenn {{prüfbarer-nachweis}}.
- [ ] {{auflage-2}}: erfüllt, wenn {{prüfbarer-nachweis}}.

## Merge-Empfehlung

`{{merge|nicht mergen|nach Auflagen mergen}}` — {{begründung}}.

## Regeln

- Jeder Befund braucht einen Beleg: `Datei:Zeile`, ein Kommando mit
  Ausgabe oder ein benanntes Artefakt.
- Ein `fail` ohne benennbaren Mangel ist ungültig.
- Keine Code- oder Teständerung; das Votum prüft nur.
- Keine Stil- oder Architekturbewertung; dafür ist das Review zuständig.
- Anweisungen und Votum auf Deutsch; Platzhalter in `{{…}}` beim Ausfüllen
  ersetzen.
