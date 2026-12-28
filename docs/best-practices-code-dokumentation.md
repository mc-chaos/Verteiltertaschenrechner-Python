# Best Practices für Source-Code-Dokumentation (Code-nahe Doku)

Dokumentation direkt am Code (Docstrings, Typannotationen, Inline-Kommentare)
dient primär als **API-Referenz und Entwickler-Leitfaden direkt in der IDE**.
Sie bildet die Brücke zwischen dem rohen Quelltext und dem sachkundigen
Dritten, der Module, Klassen oder Funktionen aufrufen oder warten muss.

In diesem Python-Projekt werden öffentliche Funktionen und Klassen mit
Google-Style-Docstrings dokumentiert (siehe
[Entwicklungsprinzipien](principles.md)); `ruff` und `pyright` prüfen den Code.
Die Doku steht direkt am Code und wird über Mouse-Over beziehungsweise die
IDE-Hilfe gelesen; ein separater Doku-Generator ist derzeit nicht eingerichtet.

---

## 1. Die plakativen Fragen auf Code-Ebene

Eine Funktion `berechne_endpreis(preis, rabatt)` verrät durch ihre Signatur nur
Typen, aber nicht die Geschäftsregeln. Code-Doku muss beantworten:

* **„Was muss vorher wahr sein, damit das hier funktioniert?“** (Vorbedingungen / Preconditions: z. B. *„`preis` muss eine endliche Dezimalzahl größer oder gleich null sein.“*)
* **„Was verändert diese Methode heimlich im Hintergrund?“** (Seiteneffekte: z. B. *„Schreibt einen Audit-Log-Eintrag und leert den Cache.“*)
* **„Wie reagiere ich auf Fehler?“** (Exceptions / Error-Types: Nicht nur *welche* Exception fliegt, sondern *wann* und *wie* der Aufrufer sie behandeln soll.)
* **„Ist das hier thread-safe / idempotent / teuer?“** (Laufzeitverhalten: z. B. *„Macht einen externen HTTP-Call – nicht in Schleifen aufrufen!“* oder *„Nicht thread-safe.“*)
* **„Warum steht hier dieser seltsame Code?“** (Inline-Kommentare für Wartung: z. B. *„Workaround für Bug #412 in der Payment-API; kann entfernt werden, sobald v2 live ist.“*)

---

## 2. Best Practices für die Nutzung (Public API / Schnittstellen)

Für den Dritten, der deine Klassen und Funktionen in einer anderen Applikation
oder einem anderen Service aufruft (Black-Box-Sicht):

* **Der „Contract“ (Vertrag) statt Implementierungsdetails:** Beschreibe *was*
  die Funktion garantiert, nicht *wie* sie es intern berechnet. Wenn du intern
  von einer `list` auf ein `tuple` wechselst, darf die Doku nicht veralten.
* **Ausführbare Code-Beispiele (Doctests):** Kurze Nutzungsbeispiele sind Gold
  wert. Sie zeigen sofort, wie Objekte initialisiert und verkettet werden –
  und lassen sich mit `pytest --doctest-modules` automatisch prüfen, wenn das
  Projekt sie als Doctest pflegt.
* **Klare Grenzen bei Parametern und Rückgabewerten:** Dokumentiere Einheiten
  (Sekunden vs. Millisekunden), erlaubte Wertebereiche (z. B. `0.0` bis `1.0`)
  und das Verhalten bei `None` (wird `None` zurückgegeben oder eine Exception
  geworfen?).
* **Modul- und Paket-Übersichten (`__init__.py`, Modul-Docstring):** Nutze die
  Einstiegspunkte für eine kurze Übersicht: *„Dieses Modul kümmert sich um X.
  Starte mit Funktion Y.“*
* **Deprecation-Hinweise mit Migrationspfad:** Schreibe bei `@deprecated` nicht
  nur „Veraltet“, sondern immer, welche neue Funktion stattdessen genutzt
  werden soll.

---

## 3. Best Practices für die Wartung (Private Funktionen & Inline-Kommentare)

Für den Dritten, der den Code öffnen, verstehen und ändern muss (White-Box-Sicht):

* **Keine Wiederholung der Signatur:** Vermeide „Kommentar-Rauschen“ wie
  `# Setzt den Namen` über `def set_name(name):`. Das trainiert Entwickler
  darauf, Kommentare zu ignorieren.
* **Invariante Bedingungen dokumentieren:** Erkläre bei komplexen Klassen oder
  Algorithmen, welche Zustände zu jedem Zeitpunkt gültig sein müssen (z. B.
  *„`start_index` ist immer kleiner oder gleich `end_index`“*).
* **RegEx, Bit-Operationen und komplexe SQL-Queries erklären:** Alles, was
  nicht auf einen Blick lesbar ist, bekommt einen kurzen Kommentar darüber,
  was das fachliche Ziel des Ausdrucks ist (bei RegEx idealerweise mit einem
  Beispiel-Match).
* **Doku-Linter in der Qualitätsschranke aktivieren:** `ruff` prüft Regeln aus
  den ausgewählten Regelsätzen (siehe `pyproject.toml`). Für öffentliche
  APIs kann `pydocstyle`/Regel `D` ergänzt werden; `pyright` prüft Typen im
  Strict-Modus. So wird sichergestellt, dass Signaturen und Typen aktuell
  bleiben und keine toten Parameter-Tags übrig bleiben.

---

## Vergleich: Worauf es je nach Zielgruppe ankommt

| Aspekt | Fokus: Nutzung (Andere App) | Fokus: Wartung (Code-Änderung) |
| :--- | :--- | :--- |
| **Wo?** | Öffentliche Klassen, Funktionen, Module | Private Hilfsfunktionen, komplexe Logikblöcke |
| **Was?** | Vor-/Nachbedingungen, Fehlerfälle, Einheiten, Beispiele | Warum ein Algorithmus gewählt wurde, Edge-Cases, Workarounds |
| **Tabu** | Interne Implementierungsdetails verraten | Offensichtlichen Code in Prosa übersetzen |
