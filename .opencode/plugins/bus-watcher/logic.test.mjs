// Test der Bus-Watcher-Logik ohne OpenCode: node logic.test.mjs
// (im Workroot ausführen; legt ein Kratzverzeichnis unter tmp/ an)
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { createBusWatcher } from "./logic.mjs";

const base = fs.mkdtempSync(path.join(process.cwd(), "tmp", "bus-watcher-"));
const busDir = path.join(base, "bus");
const project = "opencode-slim-test";
const sender = "alpha";

fs.mkdirSync(path.join(busDir, "peers"), { recursive: true });
fs.mkdirSync(path.join(busDir, "inbox", project), { recursive: true });
fs.writeFileSync(
  path.join(busDir, "peers", `${project}.json`),
  JSON.stringify({ cursor: { inbox: { ts: "", names: [] } } }),
);
fs.writeFileSync(
  path.join(busDir, "peers", `${sender}.json`),
  JSON.stringify({ project: sender, path: base }),
);

const calls = [];
const session = {
  list: async () => ({
    items: [{ id: "ses_main", directory: base, agent: "orchestrator", time: { updated: 1 } }],
  }),
  prompt: async (input) => {
    calls.push({ type: "prompt", input });
  },
  compact: async (input) => {
    calls.push({ type: "compact", input });
  },
};

const watcher = createBusWatcher({
  session,
  busDir,
  projectID: project,
  graceMs: 0,
  log: (line) => console.error(line),
});

function drop(name, payload) {
  const file = path.join(busDir, "inbox", project, name);
  fs.writeFileSync(file, JSON.stringify(payload));
  const old = new Date(Date.now() - 60_000);
  fs.utimesSync(file, old, old);
}

drop("20260101T000000.000Z-alpha-aaaa.json", {
  schema: 1,
  id: "msg-1",
  kind: "message",
  from: sender,
  to: project,
  ts: "2026-01-01T00:00:00.000Z",
  subject: "Ping",
  text: "Hallo",
});
await watcher.scan();
assert.equal(calls.length, 1, "genau eine Zustellung");
assert.equal(calls[0].type, "prompt");
assert.match(calls[0].input.text, /msg-1/);
assert.equal(calls[0].input.delivery, "queue");

await watcher.scan();
assert.equal(calls.length, 1, "keine Doppelzustellung");

drop("20260101T000001.000Z-alpha-bbbb.json", {
  schema: 1,
  id: "tsk-1",
  kind: "task",
  from: sender,
  to: project,
  ts: "2026-01-01T00:00:01.000Z",
  state: "submitted",
  subject: "Bestellung: /compact (nach M9)",
  text: "Projekt: alpha",
});
await watcher.scan();
assert.ok(calls.some((call) => call.type === "compact"), "compact wurde angefordert");
const eventFiles = fs
  .readdirSync(path.join(busDir, "inbox", sender))
  .filter((name) => name.endsWith(".json"));
assert.equal(eventFiles.length, 1, "genau ein Antwort-Event");
const event = JSON.parse(
  fs.readFileSync(path.join(busDir, "inbox", sender, eventFiles[0]), "utf8"),
);
assert.equal(event.kind, "event");
assert.equal(event.task, "tsk-1");
assert.equal(event.state, "completed");

fs.rmSync(base, { recursive: true, force: true });
console.log("bus-watcher logic: ok");
