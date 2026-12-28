# Review: {{titel}}

## Auftrag und Umfang

Prüfe {{task-id}} und den zugehörigen Diff: {{dateien-branch-oder-pr}}.
Lies neben dem Diff auch den berührten Code, Aufrufer, Tests und relevante
Dokumentation. Verfolge den tatsächlichen Datenfluss und berücksichtige die
im Projekt belegte erwartete Last.

## Prüfkategorien

- **Bug:** falsches Ergebnis, Absturz, Randfall oder beschädigter Aufrufer.
- **Risk:** Sicherheitslücke, Datenverlust oder fragile Fehlerbehandlung.
- **Scale:** Fehler unter der erwarteten Last, etwa Rennen oder ungebremstes
  Wachstum.
- **Missing Test:** riskante neue Logik ohne Test, der einen Fehler aufdeckt.
- **Speed:** relevante Verlangsamung oder belegbarer Aufwand in einem heißen
  Pfad.
- **Lean:** unnötiger Code, vorhandene Wiederverwendung oder unbegründete
  Abstraktion.

## Prüfregeln

- Jeder Befund braucht einen konkreten Fall: Diese Eingabe oder Situation führt
  zu diesem falschen Ergebnis. Ohne belegbaren Fall kein Befund.
- Lies vor dem Bericht die betroffenen Zeilen erneut und prüfe Aufrufer,
  Randbedingungen und Belege gegen den tatsächlichen Code.
- Ein `shortcut:`-Kommentar mit benannter Grenze und Zeitpunkt zur Eskalation
  ist eine dokumentierte Entscheidung, kein Befund. Nur wenn die erwartete
  Nutzung die Grenze bereits überschreitet, ist das relevant.
- Schlage den kleinsten funktionierenden Fix vor. Keine vagen Aufforderungen
  wie „Refactoring erwägen“.
- Formuliere kompakt: ein Befund pro Zeile oder klar getrenntem Block. Keine
  Einleitungen wie „Mir ist aufgefallen, dass …“, kein Hedging und keine
  Wiederholung dessen, was der Diff bereits zeigt.
- Verwende exakte Zeilennummern und schreibe Symbolnamen in Backticks. Bei
  Unsicherheit stelle eine echte Frage statt eines als Vorschlag verkleideten
  Befunds.
- Jeder Befund enthält vier Teile: **Was ist das?**, **Problem**, **Fix** und
  **Was passiert, wenn wir es lassen?**

## Ergebnis und Ablage

Lege das Votum unter `review/{{gate}}/{{task-id}}.md` ab. Verwende ausschließlich
das Projektschema:

- `pass` — keine blockierenden Befunde.
- `fail` — mindestens ein konkret belegter, noch offener Mangel; mit Datei,
  Zeile und Nachweis.
- `fail-mit-Auflagen` — Freigabe mit einzeln prüfbaren Auflagen.

Führe die Prüfkategorien und Befunde kompakt auf. Übernimm kein abweichendes
Verdict-Schema. Wenn etwas Relevantes nicht geprüft werden konnte, nenne es
ausdrücklich.
