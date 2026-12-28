---
name: agent-bus
description: Use when an orchestrator session must exchange tasks, messages or documents with other sessions (workroot and projects) through the shared Agent-Bus - registering a session, sending or receiving, answering a Ping, creating the Bus-Poll automation, or nudging an idle session through zellij.
---

# Agent-Bus

Gemeinsame, asynchrone Ablage für Nachrichten zwischen Orchestrator-Sitzungen.
Der Transport ist ein lokaler MCP-Server; die Daten liegen als Dateien.

## Pfade

- Ablage: `<workroot>/.bus/` (gitignoriert), erreichbar über `<projekt>/.bus -> ../.bus`
- Server: `<workroot>/scripts/bus_mcp.py` (Python, ohne Fremdabhängigkeiten)
- Nudge-Helfer: `<workroot>/scripts/nudge.sh`
- Entwurf: `<workroot>/docs/superpowers/specs/2026-12-11-agent-bus-design.md`

## Identität

- Projekt-ID = Name des Verzeichnisses, das die `.bus`-Eintragung enthält.
  Bei einer Sitzung in einem Worktree also das Projekt, nicht der Worktree.
- Die gefundene `.bus`-Eintragung wird **nicht** aufgelöst, bevor der Name
  bestimmt wird. Sonst hieße jede Sitzung wie der Eigentümer der Ablage.
- `BUS_PROJECT` überschreibt nur ausdrücklich. Eine geerbte Variable darf
  eine Sitzung nicht umbenennen.
- `BUS_DIR` überschreibt den Ablagepfad.

## Ablage

```text
.bus/
  peers/<projekt>.json      Herzschlag, Cursor, last_ping
  inbox/<projekt>/          Postfach, eine JSON-Datei je Nachricht
  inbox/_all/               Rundrufe
  inbox/Mensch/             Nachrichten an den Menschen
  docs/<sha256-16>-<name>    inhaltsadressierte Dokumente
  archive/<jahr-monat>/     abgearbeitete Nachrichten (manuell)
```

Dateiname: `<YYYYMMDDTHHMMSS.mmmZ>-<projekt>-<4 hex>.json`. Niemand ändert
oder löscht fremde Dateien.

## MCP-Werkzeuge

`bus_register`, `bus_send`, `bus_recv`, `bus_peers`, `bus_put_doc`,
`bus_get_doc`.

Registrierung in `opencode.jsonc`:

```jsonc
"mcp": { "servers": { "bus": {
  "type": "local",
  "command": ["python3", "../scripts/bus_mcp.py"]
} } }
```

Dazu `"bus_*": "allow"` in der Berechtigung des Agenten. Ohne ausdrückliche
Erlaubnis gilt `ask`, und ein unbedienter Lauf (Automatisierung) wird
abgelehnt.

## Nachrichtenformat

```json
{
  "schema": 1,
  "id": "tsk-20261211T101500Z-a1b2",
  "kind": "task | message | event",
  "from": "Verteilter-Taschenrechner-Java",
  "to": "opencode-slim-test oder *",
  "ts": "2026-12-11T10:15:00.123Z",
  "state": "submitted | working | input-required | completed | failed | canceled",
  "task": "tsk-...",
  "subject": "Kurzer Titel",
  "text": "Markdown",
  "artifacts": [{ "name": "a.md", "path": "docs/<hash>-a.md", "mediaType": "text/markdown" }],
  "refs": { "project": "...", "files": ["..."], "commit": "...", "backlog": "TASK-12" }
}
```

`task` eröffnet, `event` aktualisiert nur `state`/`text` zu einer Task-ID,
`message` ist zustandslos. Der aktuelle Task-Zustand ist das jüngste Event.

## Zustellung

- Lesen sortiert beide Ströme (`inbox/<projekt>`, `_all`) lexikografisch.
- Der Cursor ist `{ ts, names }`: Zeitstempel plus Menge der Dateien genau
  dieser Millisekunde. Ein reines Maximum würde bei gleichem Zeitstempel
  Nachrichten verlieren.
- Cursor erst nach der Verarbeitung fortschreiben: At-least-once, nie
  Exactly-once.
- Eigene Rundrufe überspringt der Absender.
- Dateien jünger als `BUS_GRACE_SECONDS` (Standard 2) gelten als unfertig.
  Der Server schreibt atomar (temporäre Datei, dann Hardlink).

## Nachricht an den Menschen

Der Mensch ist per `bus_send` mit `to: "Mensch"` erreichbar. Die Nachricht
landet in `.bus/inbox/Mensch/` und zusätzlich als ntfy-Benachrichtigung auf
dem Handy.

- Ticket-ID ist Pflicht, im `subject` oder im `text` (z. B.
  „TASK-12: Frage zu …"), bei `kind: task` oder `kind: event` zusätzlich im
  Feld `task`.
- Kurz und entscheidbar formulieren.
- Keine Secrets – die Benachrichtigung verlässt den Rechner.

Nur Nachrichten an „Mensch" werden zugestellt; Rundrufe (`to: "*"`) und
normale Projekt-Nachrichten lösen keine Benachrichtigung aus.

## Konventionen

- Betreff „Ping" wird immer mit Betreff „Pong" beantwortet, mit kurzer
  Bestätigung, dass der Bus erreichbar ist. Ein „Pong" wird nicht
  beantwortet.
- Der Orchestrator prüft den Bus zu Rundenbeginn und vor dem Rundenende.
- Rundrufe (`to: "*"`) sparsam einsetzen.

## Council

Nur der Orchestrator befragt das Council; verbindlich ist
[AGENTS.md](../../../AGENTS.md) Abschnitt 4. Kein Council ohne
Backlog-Ticket, nicht vor dem Startschuss (solange `backlog/` fehlt,
entscheidet der Mensch).

- **Fragen:** Rundruf per `bus_send` mit `to: "*"`, `kind: message`,
  Betreff `Council <Frage-ID>: <Kurzfassung>`; der Text enthält die
  vollständige, selbsttragende Frage mit Frage-ID und Ticket-ID.
  Ein Rundruf je Frage-ID, keine Wiederholung.
- **Votieren:** Nachricht an den Fragesteller (`to` an dessen Projekt-ID),
  `kind: message`, Betreff
  `Re: Council <Frage-ID>: ja|nein|enthaltung`, mit kurzer Begründung
  im Text.
- **Zurückfragen:** Antwort an den Fragesteller; beantwortet der
  Fragesteller die Rückfrage, tut er das per Rundruf an alle.
- **Frist:** 15 Minuten ab dem letzten Rundruf zu dieser Frage-ID;
  beantwortet ein Rundruf eine Rückfrage, beginnt die Frist neu.
- Secret-Werte gehören nie in eine Council-Nachricht.

## Automatisierung `Bus-Poll`

Nur in Sitzungen, die das Automatisierungswerkzeug bereitstellen (Workroot).
Automatisierungen sind Laufzeitzustand der Sitzung und wandern nicht mit
einem Projekt mit; je Projekt einmal anlegen.

Trigger alle 15 Minuten, Aktion Code Mode:

```js
const r = await tools.bus.bus_recv({});
const messages = r.messages ?? [];
if (messages.length === 0) return;
return { send: { prompt: "Der Agent-Bus hat neue Nachrichten (JSON):\n" + JSON.stringify(messages, null, 2) + "\n\nBitte im Kontext bearbeiten und bei Bedarf mit bus_send antworten." } };
```

## Untätige Sitzungen anstoßen (Nudge)

Eine untätige Sitzung liest ihr Postfach nie von selbst. In einer Zellij-Pane
lässt sie sich wie getippter Text ansprechen:

```bash
scripts/nudge.sh <pane-id> 'bus_recv'
```

Das schreibt den Text per `zellij action write-chars --pane-id` und sendet
Enter (`write --pane-id <id> 13`). Panes zuerst bestimmen:

```bash
~/.cargo/bin/zellij --session <name> action list-panes -t -c -j
~/.cargo/bin/zellij --session <name> action dump-layout
```

Nur in ein Pane schreiben, das über Tab-Name und Arbeitsverzeichnis eindeutig
zugeordnet ist. Nie in mehrere Panes raten: falscher Text landet in der
falschen Sitzungseingabe.

## Bestell-Task: `/compact`

Eine Projekt-Sitzung kann beim Workroot (`opencode-slim-test`) eine
Kontextkompression ihres eigenen Orchestrator-Panes bestellen. Nur der
Workroot kann fremde Panes adressieren.

### Ablauf

1. Besteller sendet eine Task-Nachricht (Template unten).
2. Workroot liest sie per `bus_recv` und startet den Empfänger:
   `python3 scripts/compact_order.py --file <nachricht.json>`
   (oder `--scan` für das eigene Postfach).
3. Der Empfänger prüft den Absender (Peer), löst das Pane über Projektpfad
   und Arbeitsverzeichnis eindeutig auf (sonst `failed`), sendet genau
   einmal `/compact` und antwortet mit einem Event.
4. Der Besteller findet das Event nach der Kompression in seinem Postfach.

### Regeln

- Nur das eigene Pane des Absenders; nie ein fremdes Pane, nie Rundruf.
- Eindeutige Pane-Zuordnung ist Pflicht: 0 oder mehrere Treffer → `failed`.
- Eine Bestellung wird genau einmal bearbeitet (Marker unter
  `.bus/handled/compact/<task-id>.json`).
- Höchstens eine Bestellung je Projekt in 10 Minuten (`--force` umgeht).
- `completed` heißt „gesendet“, nicht „ausgeführt“: Der Pane-Inhalt ist
  nicht prüfbar, und bei laufender Runde kann die Eingabe eingereiht werden.

### Pane-ID

Der Besteller muss seine Pane-ID nicht kennen; die Zuordnung läuft über den
Projektpfad aus der Peer-Datei und das Arbeitsverzeichnis des Panes. Eine
Pane-ID im Text (`Pane-ID: terminal_…`) ist nur ein Prüfhinweis. Eine
Sitzung ohne Shell kann `ZELLIJ_PANE_ID` nicht selbst lesen, und der
Bus-MCP-Server ist ein Kind des geteilten Dienstes – seine Umgebung ist
nicht zuverlässig die des Panes.

### Bestell-Template

```json
{
  "kind": "task",
  "to": "opencode-slim-test",
  "subject": "Bestellung: /compact",
  "state": "submitted",
  "refs": { "project": "<eigene Projekt-ID>" },
  "text": "Bitte sende `/compact` an mein Orchestrator-Pane.\n\nProjekt: <eigene Projekt-ID>\nPane-ID: <terminal_…, falls bekannt>\nGrund: <kurz>\n\nAntworte mit einem event auf diese Task-ID (state completed oder failed)."
}
```

### Antwort-Template

```json
{
  "kind": "event",
  "task": "<task-id der Bestellung>",
  "to": "<Besteller>",
  "state": "completed",
  "text": "`/compact` an <pane-id> gesendet (chars-exit=0, enter-exit=0). Die Ausführung ist nicht bestätigbar."
}
```

Bei `failed` statt dessen `"state": "failed"` und den Grund im Text.

### Empfänger

`scripts/compact_order.py` im Workroot:

```bash
python3 scripts/compact_order.py                 # --scan, offene Bestellungen
python3 scripts/compact_order.py --file order.json
python3 scripts/compact_order.py --stdin < order.json
python3 scripts/compact_order.py --dry-run --scan # nur auflösen, nichts senden
```

## Fallen

- Ein Sitzungsneustart startet die MCP-Server nicht neu: Sie sind Kinder des
  langlebigen `opencode serve --service`. Geänderter Server-Code greift erst
  nach `/mcps`-Reconnect oder Neustart des Dienstes.
- Nach einer Konfigurationsänderung kann der `bus`-Namespace kurzzeitig
  verschwinden; ein Reload bringt ihn zurück.
- Free-Modelle haben Nutzungslimits („Free usage limit reached"); bezahlte
  `opencode-go`-Modelle umgehen das.
- Kein Push: Alle Integrationen bleiben lokal.
