import assert from "node:assert/strict";
import { test } from "node:test";
import type { MyBot } from "./builder.ts";
import { judgeSeries, nextVersion, settleVersion, tallyOf } from "./improve.ts";

const BOT: MyBot = { id: "1", name: "Rex", model: "gpt-6-luna", idea: "", strategy: "Run.", code: "old", works: true };
const draft = (code: string) => ({ strategy: "", hypothesis: "Too\n few units.", change: "Build more.", code });

test("a version that is kept replaces the code, and both choices are remembered", () => {
  const second = settleVersion(BOT, nextVersion(BOT, draft("two")), { won: 5, lost: 14, drawn: 1 }, false);
  assert.equal(second.code, "old");
  assert.equal(second.version, undefined);
  assert.match(second.notes?.[0] ?? "", /^- v2, a change to v1\. Hypothesis: Too few units\. .*won 5, lost 14 and drew 1.*rejected/);

  const third = settleVersion(second, nextVersion(second, draft("three")), { won: 15, lost: 5, drawn: 0 }, true);
  assert.deepEqual([third.code, third.version, third.change, third.name], ["three", 3, "Build more.", "Rex"]);
  assert.match(third.notes?.[1] ?? "", /^- v3, a change to v1\..*It was kept\.$/);
});

test("three long notes still fit into what the server accepts", () => {
  let bot = BOT;
  const long = { strategy: "", hypothesis: "x".repeat(5000), change: "y".repeat(5000), code: "c" };
  for (let i = 0; i < 3; i++) bot = settleVersion(bot, nextVersion(bot, long), { won: 10, lost: 10, drawn: 0 }, true);
  assert.ok((bot.notes ?? []).join("\n").length < 4000);
});

test("a model that forgets the headings still gets its text remembered", () => {
  const version = nextVersion(BOT, { strategy: "I build more now.", hypothesis: "", change: "", code: "c" });
  assert.equal(version.hypothesis, "I build more now.");
});

test("a close result isn't called better", () => {
  assert.deepEqual(tallyOf(["new", "old", null, "new"]), { won: 2, lost: 1, drawn: 1 });
  assert.match(judgeSeries({ won: 15, lost: 5, drawn: 0 }), /clearly better/);
  assert.match(judgeSeries({ won: 12, lost: 8, drawn: 0 }), /new version did better, but .* luck/);
  assert.match(judgeSeries({ won: 3, lost: 17, drawn: 0 }), /clearly worse/);
  assert.match(judgeSeries({ won: 0, lost: 0, drawn: 20 }), /no difference/);
});
