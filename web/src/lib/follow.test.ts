import assert from "node:assert/strict";
import { test } from "node:test";
import { moments, positionAt, unitCount, unitNear, unitPath } from "./follow.ts";
import { Match } from "./match.ts";
import type { Frame, Replay } from "./types.ts";

/** A 4x4 match. Blue's unit 0 walks right along the top row; orange's unit 1 stays in the last
 *  cell; blue gets unit 2 on turn 2. */
function replay(): Replay {
  const frames: Frame[] = [
    { u: [0, 0, 0, 0, 1, 1, 3, 3], p: [0, 31], e: [5], n: [0, 0] },
    { u: [0, 0, 1, 0, 1, 1, 3, 3], p: [2], e: [5], n: [0, 0] },
    { u: [0, 0, 2, 0, 1, 1, 3, 3, 2, 0, 0, 0], p: [4], e: [], n: [1, 0] },
    { u: [0, 0, 2, 0, 1, 1, 3, 3, 2, 0, 0, 1], p: [8], e: [], n: [1, 0] },
  ];
  const player = { bot: "x", version: 1, author: "human" };
  return {
    id: 1,
    kind: "closest",
    reason: "",
    players: [player, player],
    scores: [4, 1],
    winner: 0,
    width: 4,
    height: 4,
    frames,
  };
}

test("the board can be read at any turn", () => {
  const match = new Match(replay());
  assert.equal(match.turns, 3);
  assert.deepEqual(match.scores, [[1, 1], [2, 1], [3, 1], [4, 1]]);
});

test("a unit's path counts only the cells it painted itself", () => {
  const first = unitPath(replay(), 0);
  assert.deepEqual(first?.x, [0, 1, 2, 2]);
  assert.deepEqual(first?.painted, [0, 1, 2, 2]);
  const second = unitPath(replay(), 2);
  assert.deepEqual([second?.born, second?.owner, second?.number], [2, 0, 2]);
  assert.deepEqual(second?.painted, [0, 1]);
  assert.equal(unitPath(replay(), 99), null);
});

test("units glide between turns and stay put before they are born", () => {
  const first = unitPath(replay(), 0);
  const second = unitPath(replay(), 2);
  assert.ok(first && second);
  assert.deepEqual(positionAt(first, 0.5), [0.5, 0]);
  assert.deepEqual(positionAt(first, 99), [2, 0]);
  assert.deepEqual(positionAt(second, 0), [0, 0]);
});

test("a click picks the closest unit, or none", () => {
  assert.equal(unitNear(replay(), 0, 0.9, 0.9), 0);
  assert.equal(unitNear(replay(), 0, 3.5, 3.4), 1);
  assert.equal(unitNear(replay(), 0, 2, 2), null);
});

test("moments are in order and name the right player", () => {
  const match = new Match(replay());
  assert.equal(unitCount(match.replay, 2, 0), 2);
  assert.deepEqual(moments(match, ["Blue", "Orange"]), [{ turn: 2, text: "Blue is first to 2 units" }]);

  const wide = replay();
  const board: Frame[] = Array.from({ length: 61 }, () => ({ u: [0, 0, 0, 0, 1, 1, 3, 3], p: [], e: [], n: [0, 0] }));
  wide.width = wide.height = 24;
  board[0].p = [0, 1151];
  board[10].p = Array.from({ length: 100 }, (_, i) => (i + 100) * 2 + 1); // orange paints 100
  board[50].p = Array.from({ length: 200 }, (_, i) => (i + 100) * 2); // blue takes them and more
  wide.frames = board;
  const story = moments(new Match(wide), ["Blue", "Orange"]);
  assert.deepEqual(
    story.map((m) => [m.turn, m.text]),
    [
      [10, "Blue is 100 cells behind"],
      [30, "Blue gains 300 cells in 20 turns"],
      [50, "Blue takes the lead for good"],
    ],
  );
});
