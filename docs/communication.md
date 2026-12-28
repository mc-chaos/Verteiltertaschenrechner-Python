# Kommunikation und Übergabe

[README](../README.md) → [docs/index.md](index.md) → **communication.md**

Agent-Bus, Kontextverbrauch und Übergabe bei Kontextverlust.

## 1. Agent-Bus

Der Agent-Bus ist die gemeinsame Ablage für Nachrichten zwischen den
Orchestrator-Sitzungen (Workroot und Projekte) und für den Austausch von
Dokumenten. Er ist asynchron: Eine Nachricht wartet, bis die Ziel-Sitzung sie
liest. Er verbindet Projekte und Workroot, ohne dass eine Sitzung in einer
anderen gestartet werden muss oder ein Mensch weiterreicht.

Eine Nachricht mit dem Betreff „Ping“ wird immer mit dem Betreff „Pong“
beantwortet, samt kurzer Bestätigung, dass der Bus erreichbar ist. Ein „Pong“
wird nicht beantwortet: Der Round-Trip endet mit dem Pong. Der Orchestrator
prüft den Bus zu Beginn jeder Runde und vor dem Rundenende mit `bus_recv` und
bearbeitet neue Nachrichten.

Die verbindliche Bus-Regel steht in [AGENTS.md](../AGENTS.md) (Abschnitt
„Nicht verhandelbare Regeln“). In `opencode.jsonc` ist der Bus als lokaler
MCP-Server (`bus`) konfiguriert; das Skript liegt im Workroot unter
`../scripts/bus_mcp.py`.

### Bus sparsam nutzen

Nachrichten bleiben kurz: Der Empfänger liest nur Betreff und Kern und
antwortet knapp. Große Inhalte gehören nicht in die Nachricht, sondern als
Dokument in das Repository; die Nachricht verweist nur auf den Pfad.
Bus-Dokumente über `bus_put_doc` liegen als Laufzeitzustand in `.bus/`
und werden nicht versioniert; für dauerhafte Inhalte ist das Repository
die Ablage. Rundrufe erreichen alle Sitzungen und belegen alle
Postfächer, darum werden sie selten eingesetzt.

### Nachricht an den Menschen

Der Mensch ist per `bus_send` mit `to: "Mensch"` erreichbar. Die Nachricht
landet in `.bus/inbox/Mensch/` und zusätzlich als **ntfy-Benachrichtigung
auf dem Handy**.

- **Ticket-ID ist Pflicht**, im `subject` oder im `text` (z. B.
  „TASK-12: Frage zu …“), bei `kind: task` oder `kind: event` zusätzlich im
  Feld `task`.
- **Kurz und entscheidbar** formulieren.
- **Keine Secrets** – die Benachrichtigung verlässt den Rechner.

Nur Nachrichten an „Mensch“ werden zugestellt; Rundrufe (`to: "*"`) und
normale Projekt-Nachrichten lösen keine Benachrichtigung aus.

### Council

Steht der Orchestrator vor einer Frage, die sonst der Mensch beantworten
müsste, kann er die anderen Bus-Sitzungen als Council befragen, statt den
Menschen zu fragen. Der Rundruf läuft über `bus_send` mit `to: "*"`,
`kind: message`; ein eigenes Broadcast-Werkzeug gibt es nicht. Die Zustellung
erfolgt über `inbox/_all/` und das eigene Postfach; den eigenen Rundruf
überspringt der Absender. Antworten gehen einzeln in das Postfach des
Fragestellers, mit dem Betreff
`Re: Council <Frage-ID>: ja|nein|enthaltung`. Rundrufe belegen alle
Postfächer, darum werden sie sparsam eingesetzt. Die verbindliche Regel steht
in [AGENTS.md](../AGENTS.md) (Stichpunkt „Council“); hier wird nur der
Bus-Mechanismus beschrieben.

### Bus-Automatisierung `Bus-Poll`

Wo das Automatisierungswerkzeug verfügbar ist, wird einmal je Projekt eine
Automatisierung `Bus-Poll` angelegt (Intervall 15 Minuten). Sie führt eine
Code-Aktion aus, die den Bus abfragt und nur bei neuen Nachrichten einen
Prompt in die Sitzung schickt:

```js
const r = await tools.bus.bus_recv({});
const messages = r.messages ?? [];
if (messages.length === 0) return;
return { send: { prompt: "Der Agent-Bus hat neue Nachrichten (JSON):\n" + JSON.stringify(messages, null, 2) + "\n\nBitte im Kontext bearbeiten und bei Bedarf mit bus_send antworten." } };
```

Prompt zum Anlegen: „Lege im aktuellen Projekt die Automatisierung `Bus-Poll`
an, falls sie fehlt (`automation.list` prüfen): Trigger alle 15 Minuten,
Aktion Code Mode mit genau dem Skript aus `docs/communication.md`.
Automatisierungen sind Laufzeitzustand der Sitzung und werden nicht mit dem
Projekt kopiert.“

## 2. Kontext und Übergabe

- Der Kontext wird sparsam gehalten. Wird er zu groß, kann die
  Orchestrator-Sitzung ein `/compact` per Bus bestellen (`bus_send` an
  `opencode-slim-test` mit `kind: task`, `subject: "Bestellung: /compact"`,
  `state: submitted`, `refs: {"project": "<eigene Projekt-ID>"}` und kurzem
  Grund); die Antwort ist ein Event (`completed` heißt gesendet, nicht
  ausgeführt).
- Vor der Kontextgrenze arbeitet der Orchestrator nicht weiter, sondern
  schreibt die Übergabe.
- Die Übergabe ist `docs/uebergabe.md`, kein Chat-Text: Stand je Task, nächste
  Schritte, offene Entscheidungen, bekannte Fallen, prüfende Befehle.
- Er meldet ausdrücklich, dass er übergibt, und beendet die Arbeit.

Rückverweis: [AGENTS.md](../AGENTS.md).
