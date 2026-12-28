// Bus-Watcher-Kern: liest ungelesene Agent-Bus-Nachrichten und stellt sie der
// zuständigen Sitzung zu. Bewusst ohne OpenCode-Abhängigkeiten, damit die
// Logik unter node testbar ist (logic.test.mjs).
//
// Zustellung: session.prompt (delivery "queue") für Nachrichten,
// session.compact für /compact-Bestellungen. Der Bus-Cursor wird nicht
// angefasst - der Empfänger bleibt Eigentümer seines Cursors (At-least-once).
// Ein Marker unter .bus/delivered/<projekt>/ verhindert Doppelzustellung.

import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";

const ORDER_PREFIX = "bestellung: /compact";
const GRACE_MS = 2000;

function stamp(date) {
  const iso = date.toISOString();
  return (
    iso.slice(0, 4) + iso.slice(5, 7) + iso.slice(8, 10) +
    "T" + iso.slice(11, 13) + iso.slice(14, 16) + iso.slice(17, 19) +
    "." + iso.slice(20, 23) + "Z"
  );
}

function slug(value) {
  return (
    String(value)
      .replace(/[^A-Za-z0-9._-]+/g, "-")
      .replace(/^-+|-+$/g, "") || "peer"
  );
}

function hex(bytes = 2) {
  return crypto.randomBytes(bytes).toString("hex");
}

function emptyCursor() {
  return { ts: "", names: [] };
}

function isNewer(name, cursor) {
  const ts = name.slice(0, 20);
  const base = cursor?.ts ?? "";
  if (ts !== base) return ts > base;
  return !(cursor?.names ?? []).includes(name);
}

function promptText(project, message) {
  return [
    `Der Agent-Bus hat eine neue Nachricht für ${project} (JSON):`,
    JSON.stringify(message, null, 2),
    "",
    "Bitte im Kontext bearbeiten und bei Bedarf mit bus_send antworten.",
    "Rufe danach bus_recv auf, um deinen Cursor fortzuschreiben - dieselben Nachrichten erscheinen dort erneut.",
  ].join("\n");
}

export function createBusWatcher({
  session,
  busDir,
  projectID,
  log = () => {},
  graceMs = GRACE_MS,
  debounceMs = 300,
}) {
  const root = path.resolve(busDir);
  const projectRoot = path.dirname(root);
  const inbox = path.join(root, "inbox", projectID);
  const markers = path.join(root, "delivered", projectID);
  const peerFile = path.join(root, "peers", `${slug(projectID)}.json`);

  let watcher = null;
  let timer = null;
  let running = false;
  let dirty = false;

  function cursor() {
    try {
      const data = JSON.parse(fs.readFileSync(peerFile, "utf8"));
      return data.cursor?.inbox ?? emptyCursor();
    } catch {
      return emptyCursor();
    }
  }

  function candidates() {
    if (!fs.existsSync(inbox)) return [];
    const current = cursor();
    return fs
      .readdirSync(inbox)
      .filter((name) => name.endsWith(".json") && isNewer(name, current))
      .sort()
      .map((name) => path.join(inbox, name));
  }

  let lastListSample = null;

  async function resolveSession() {
    const page = await session.list({ directory: projectRoot, limit: 50 });
    const raw = Array.isArray(page) ? page : page?.items ?? page?.sessions ?? page?.data ?? [];
    lastListSample = JSON.stringify(raw[0] ?? page ?? null).slice(0, 500);
    const items = raw
      .map((entry) => entry?.info ?? entry)
      .filter(Boolean)
      .map((entry) => {
        const directory = entry.location?.directory ?? entry.directory;
        return {
          ...entry,
          directory: typeof directory === "string" ? path.resolve(directory) : "",
        };
      });
    const local = items.filter((entry) => !entry.parentID && entry.directory === projectRoot);
    const orchestrators = local.filter((entry) => entry.agent === "orchestrator");
    const pool = orchestrators.length > 0 ? orchestrators : local;
    pool.sort((a, b) => (b.time?.updated ?? 0) - (a.time?.updated ?? 0));
    return pool[0];
  }

  function claim(marker) {
    try {
      fs.mkdirSync(path.dirname(marker), { recursive: true });
      fs.writeFileSync(marker, JSON.stringify({ state: "pending" }), { flag: "wx" });
      return true;
    } catch (error) {
      if (error.code === "EEXIST") return false;
      throw error;
    }
  }

  function finish(marker, payload) {
    fs.writeFileSync(marker, JSON.stringify(payload, null, 2) + "\n");
  }

  function knownPeer(project) {
    return fs.existsSync(path.join(root, "peers", `${slug(project)}.json`));
  }

  function replyEvent(order, state, text) {
    const now = new Date();
    const st = stamp(now);
    const payload = {
      schema: 1,
      id: `evt-${st}-${hex()}`,
      kind: "event",
      from: projectID,
      to: order.from,
      ts: now.toISOString(),
      state,
      task: order.id,
      text,
    };
    const directory = path.join(root, "inbox", order.from);
    fs.mkdirSync(directory, { recursive: true });
    const body = JSON.stringify(payload, null, 2) + "\n";
    for (let attempt = 0; attempt < 5; attempt += 1) {
      const final = path.join(directory, `${st}-${slug(projectID)}-${hex()}.json`);
      const tmp = path.join(directory, `.part-${hex(6)}`);
      fs.writeFileSync(tmp, body);
      try {
        fs.linkSync(tmp, final);
        return path.basename(final);
      } catch (error) {
        if (error.code !== "EEXIST") throw error;
      } finally {
        fs.rmSync(tmp, { force: true });
      }
    }
    throw new Error("kein freier Dateiname");
  }

  async function handle(file, marker) {
    let message;
    try {
      message = JSON.parse(fs.readFileSync(file, "utf8"));
    } catch (error) {
      finish(marker, { state: "failed", error: `unlesbar: ${error.message}` });
      return;
    }
    if (message.from === projectID) {
      finish(marker, { state: "skipped", reason: "eigene Nachricht" });
      return;
    }
    if (!knownPeer(message.from)) {
      finish(marker, { state: "skipped", reason: `unbekannter Absender ${message.from}` });
      return;
    }
    const target = await resolveSession();
    if (!target) {
      finish(marker, { state: "skipped", reason: "keine Sitzung", sample: lastListSample });
      log(`[bus-watcher] keine Sitzung für ${projectRoot}`);
      return;
    }
    const subject = String(message.subject ?? "").trim().toLowerCase();
    const isOrder = message.kind === "task" && subject.startsWith(ORDER_PREFIX);
    if (isOrder) {
      await session.compact({ sessionID: target.id });
      const reply = replyEvent(
        message,
        "completed",
        `\`/compact\` an ${target.id} angefordert. Die Ausführung ist nicht bestätigbar.`,
      );
      finish(marker, { state: "completed", session: target.id, task: message.id, reply });
      return;
    }
    await session.prompt({
      sessionID: target.id,
      delivery: "queue",
      text: promptText(projectID, message),
    });
    finish(marker, { state: "prompted", session: target.id, message: message.id });
  }

  async function scan() {
    if (running) {
      dirty = true;
      return;
    }
    running = true;
    let retry = false;
    try {
      do {
        dirty = false;
        for (const file of candidates()) {
          try {
            if (Date.now() - fs.statSync(file).mtimeMs < graceMs) {
              retry = true;
              continue;
            }
          } catch {
            continue;
          }
          const marker = path.join(markers, `${path.basename(file)}.json`);
          if (fs.existsSync(marker) || !claim(marker)) continue;
          try {
            await handle(file, marker);
          } catch (error) {
            finish(marker, { state: "failed", error: String(error) });
            log(`[bus-watcher] Fehler bei ${file}: ${error}`);
          }
        }
      } while (dirty);
    } finally {
      running = false;
    }
    if (retry) schedule(graceMs + 50);
  }

  function schedule(delay = debounceMs) {
    clearTimeout(timer);
    timer = setTimeout(() => {
      void scan();
    }, delay);
  }

  function start() {
    fs.mkdirSync(inbox, { recursive: true });
    fs.mkdirSync(markers, { recursive: true });
    schedule();
    try {
      watcher = fs.watch(inbox, { persistent: true }, () => schedule());
      watcher.on("error", (error) => log(`[bus-watcher] watch-Fehler: ${error}`));
    } catch (error) {
      log(`[bus-watcher] kann ${inbox} nicht beobachten: ${error}`);
    }
  }

  function stop() {
    clearTimeout(timer);
    watcher?.close();
    watcher = null;
  }

  return { scan, start, stop };
}
