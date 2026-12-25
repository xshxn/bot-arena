import assert from "node:assert/strict";
import { test } from "node:test";
import { againstHumans, familyTree, ratingsOf } from "./family.ts";
import type { Bot, Standing } from "./types.ts";

const verdict = (accepted: boolean, wins: number) => ({
  accepted,
  reason: "",
  wins,
  losses: 100 - wins,
  draws: 0,
  better: 0,
  worse: 0,
  needed: 59,
});

const bot: Bot = {
  bot: "m-1",
  author: "m",
  current: 3,
  versions: [
    { version: 1, parent: null, verdict: null },
    { version: 2, parent: 1, verdict: verdict(false, 50) },
    { version: 3, parent: 1, verdict: verdict(true, 80) },
    { version: 4, parent: 3, verdict: verdict(false, 0) },
    { version: 5, parent: 3, verdict: verdict(false, 57) },
  ],
};

const row = (name: string, version: number, author: string, score: number, against: Standing["against"]): Standing => ({
  bot: name,
  version,
  author,
  score,
  skill: score,
  uncertainty: 1,
  wins: 0,
  draws: 0,
  losses: 0,
  about: "",
  against,
});
const table = [
  row("m-1", 3, "m", 30, [null, [5, 0, 1], [6, 0, 0]]),
  row("greedy_bot", 1, "human", 20, [[1, 0, 5], null, [2, 1, 3]]),
  row("m-1", 1, "m", 10, [[0, 0, 6], [3, 1, 2], null]),
];

test("the trunk climbs with the rating and rejected versions hang below their parent", () => {
  const { nodes, branches } = familyTree(bot, ratingsOf("m-1", table), [10, 30]);
  assert.deepEqual(nodes.map((node) => node.state), ["first", "rejected", "kept", "rejected", "rejected"]);
  assert.deepEqual(nodes.map((node) => node.x), [0, 25, 50, 75, 100]);
  const [first, second, third, fourth, fifth] = nodes.map((node) => node.y);
  assert.ok(third < first, "a better rating is higher up");
  assert.ok(second > first && fourth > third, "rejected is below its parent");
  assert.ok(fourth > fifth, "a clear loss is deeper than a close one");
  assert.ok(nodes.every((node) => node.y >= 0 && node.y <= 100));
  assert.deepEqual(branches.map((branch) => branch.version), [2, 3, 4, 5]);
  assert.ok(branches[3].path.startsWith(`M50 ${third}`), "a branch starts at the parent, not at the previous version");
});

test("a kept version without a rating stays level with its parent", () => {
  const { nodes } = familyTree(bot, new Map([[1, 10]]), [10, 30]);
  assert.equal(nodes[2].y, nodes[0].y);
});

test("only matches against bots written by hand count as a fixed yardstick", () => {
  assert.deepEqual(againstHumans(table[0], table), { won: 5, played: 6 });
  assert.deepEqual(againstHumans(table[2], table), { won: 3, played: 6 });
});
