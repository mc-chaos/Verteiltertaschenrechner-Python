// Bus-Watcher als OpenCode-Plugin (V2): beobachtet das eigene Bus-Postfach
// und stellt neue Nachrichten als Prompt in die Sitzungs-Eingabe
// (delivery "queue") zu. /compact-Bestellungen werden über die Sitzungs-API
// ausgeführt statt in ein Zellij-Pane zu tippen. Der Bus-Cursor bleibt beim
// Empfänger; ein Marker unter .bus/delivered/ verhindert Doppelzustellung.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createBusWatcher } from "./logic.mjs";

// Der Host lädt die Kopien in Workroot und Projekten im selben Prozess; ein
// fester Plugin-Name würde dort als Duplikat scheitern. Der Projektname aus
// dem eigenen Ablageort (<projekt>/.opencode/plugins/bus-watcher/index.js)
// macht die ID je Kopie eindeutig, ohne dass die Datei angepasst werden muss.
const here = path.dirname(fileURLToPath(import.meta.url));
const projectDir = path.resolve(here, "../../..");
const pluginId = `bus-watcher-${path.basename(projectDir)}`;

function findBus(start) {
  let dir = path.resolve(start);
  for (;;) {
    const candidate = path.join(dir, ".bus");
    if (fs.existsSync(candidate)) return candidate;
    const parent = path.dirname(dir);
    if (parent === dir) return null;
    dir = parent;
  }
}

export default {
  id: pluginId,
  async setup(ctx) {
    const directory = ctx.location?.directory ?? process.cwd();
    const busDir = findBus(directory);
    if (!busDir) return;
    const watcher = createBusWatcher({
      session: ctx.session,
      busDir,
      projectID: path.basename(path.dirname(busDir)),
      log: (line) => console.error(line),
    });
    watcher.start();
    return () => watcher.stop();
  },
};
