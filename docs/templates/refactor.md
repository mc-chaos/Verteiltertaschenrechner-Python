# Refactoring: {{titel}}

Vor einer Umsetzung erstelle einen Plan im Feld `--plan` des Backlog-Tasks oder
ergänze ihn direkt im Task. Er umfasst betroffene Dateien, Vorgehen, Risiken und
Randfälle. Der Plan gehört nicht nach `docs/SPECS.md`. Nur der Haupt-Agent klärt
offene Fragen mit dem Menschen; Subagenten fragen nicht.
Die Spezifikation selbst steht in `docs/SPECS.md` und wird vor der Umsetzung
fortgeschrieben (bei einer Verhaltensänderung als Spec-Delta); erst danach
entstehen Test und Code.

> Die eigentlichen Tasks werden im Task-Management-Tool **backlog.md** abgelegt
> (CLI `backlog`). Siehe [Task-Management](../task-management.md).

## Ausgangslage

{{aktueller-zustand}}

## Ziel

{{angestrebte-verbesserung}}

## Scope

- {{umfang}}

## Nicht im Scope

- {{nicht-im-umfang}}

## Risiken

- {{risiken}}

## Akzeptanzkriterien

- [ ] Verhalten nach außen unverändert
- [ ] Alle Tests grün

## Referenzen

- `docs/SPECS.md`
- `docs/architecture.md`
