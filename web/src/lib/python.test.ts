/** Plays with the real Python for browsers, and with exactly the files that visitors get. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { loadPyodide } from "pyodide";
import { Match } from "./match.ts";

const read = (name: string) => JSON.parse(readFileSync(new URL(`../../public/arena/${name}`, import.meta.url), "utf8"));

test("visitors can play a match, and it can be drawn", async () => {
  const python = await loadPyodide();
  for (const [name, text] of Object.entries<string>(read("python.json"))) {
    const path = `/code/${name}`;
    python.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
    python.FS.writeFile(path, text);
  }
  python.runPython("import sys; sys.path.insert(0, '/code')");
  const arena = python.pyimport("arena.browser");
  const code = (bot: string) => read("bots.json").find((b: { bot: string }) => b.bot === bot).code;

  const beats: number[] = [];
  const played = JSON.parse(arena.play(code("collector_bot"), code("greedy_bot"), 7, (_: number, turn: number) => beats.push(turn)));
  assert.deepEqual(played.scores, [568, 8]); // the same as in the arena
  assert.equal(beats.length, 600);

  const info = { id: 0, kind: "live", reason: "", players: [], scores: played.scores, winner: played.winner };
  const match = new Match({ ...info, ...played.replay } as never);
  assert.deepEqual(match.scores[match.turns], played.scores);

  const trial = JSON.parse(arena.trial("def act(obs):\n    return {}\n", code("random_bot"), () => {}));
  assert.match(trial.problem, /won only 0 of 4/);
});
