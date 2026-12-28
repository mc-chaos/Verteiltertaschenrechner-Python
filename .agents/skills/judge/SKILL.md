---
name: judge
description: >-
  Verwenden, um das Judge-Gate für einen Task anhand seiner Abnahmekriterien,
  Nachweise und vorherigen Gate-Voten durchzuführen.
---

# Judge-Gate

Prüfe, ob alle Abnahmekriterien des Tasks erfüllt und die dafür nötigen
Nachweise vorhanden sind.

## Eingaben

- Der Task mit seinen Abnahmekriterien.
- Nachweise: Kommandos mit Ausgabe, Dateien und Prüfergebnisse.
- Voten der vorherigen Gates.

## Prüfschritte

1. Prüfe jedes Abnahmekriterium einzeln gegen die vorgelegten Nachweise.
2. Prüfe die Vollständigkeit der Nachweise; „läuft“ ist keine Aussage.
3. Prüfe, ob Auflagen aus früheren Gates noch offen sind.
4. Prüfe, ob die Dokumentation im selben Task aktualisiert wurde.
5. Prüfe, ob neue `TODO`-Kommentare ohne zugehörigen Task entstanden sind.

## Regeln

- Jeder Befund braucht einen Beleg: `Datei:Zeile`, ein Kommando mit Ausgabe
  oder ein benanntes Artefakt.
- Ein `fail` ohne benennbaren Mangel ist ungültig.
- Ändere keinen Code und keine Tests.
- Bewerte weder Stil noch Architektur; dafür ist das Review zuständig.

## Ausgabe

Schreibe das Votum selbst nach `review/judge/{{task-id}}.md`, im Format der
[Votum-Vorlage](../../../docs/templates/votum.md). Verwende `pass`, `fail`
oder `fail-mit-Auflagen`; formuliere Auflagen einzeln prüfbar. Melde das
Votum anschließend an den Auftraggeber zurück. Schreibe Anweisungen und Votum
auf Deutsch.

## Grenzen

Frage den Menschen nicht. Fehlt eine Information, die nur der Mensch
beantworten kann, lautet das Votum `fail`; nenne die offene Frage als
Mangel.
