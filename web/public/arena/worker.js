// Runs Python in its own thread, so a match never freezes the page, and the page can stop a bot that
// hangs. The Python side is src/arena/browser.py; src/lib/arena.ts talks to this file.
import { loadPyodide } from "../pyodide/pyodide.mjs";

/** Bots have no use for the network or for storage, so the door is closed before any bot runs. The
 *  headers of this file (see _headers) forbid other websites as well, in case one finds a gap. */
function lockDown() {
  const doors = ["fetch", "XMLHttpRequest", "WebSocket", "WebSocketStream", "EventSource", "WebTransport"];
  doors.push("indexedDB", "caches", "cookieStore", "BroadcastChannel", "Worker", "importScripts");
  for (const name of doors) {
    for (let place = self; place; place = Object.getPrototypeOf(place)) {
      if (Object.hasOwn(place, name)) delete place[name];
    }
    Object.defineProperty(self, name, { value: undefined });
  }
}

async function start() {
  const [python, files] = await Promise.all([
    loadPyodide({ stdout: () => {}, stderr: () => {} }),
    fetch("python.json").then((answer) => {
      if (!answer.ok) throw new Error(`python.json: HTTP ${answer.status}`);
      return answer.json();
    }),
  ]);
  for (const [name, text] of Object.entries(files)) {
    const path = `/code/${name}`;
    python.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
    python.FS.writeFile(path, text);
  }
  python.runPython("import sys; sys.path.insert(0, '/code')");
  const arena = python.pyimport("arena.browser");
  lockDown();
  return arena;
}

const ready = start();
ready.then(
  () => self.postMessage({ type: "ready" }),
  (error) => self.postMessage({ type: "broken", error: String(error) }),
);

self.onmessage = async ({ data: task }) => {
  const arena = await ready;
  const beat = (player, turn) => self.postMessage({ type: "beat", player, turn });
  try {
    let result;
    if (task.type === "read") result = arena.read_reply(task.reply, task.truncated);
    if (task.type === "trial") result = arena.trial(task.code, task.example, beat);
    if (task.type === "play") result = arena.play(task.first, task.second, task.seed, beat, task.explain);
    self.postMessage({ type: "done", result: JSON.parse(result) });
  } catch (error) {
    self.postMessage({ type: "failed", error: String(error) });
  }
};
