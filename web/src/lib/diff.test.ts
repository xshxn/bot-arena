import assert from "node:assert/strict";
import { test } from "node:test";
import { diffLines, fold, tokens } from "./diff.ts";

const short = (before: string, after: string) =>
  diffLines(before, after).map((line) => `${{ same: " ", added: "+", removed: "-" }[line.kind]}${line.number} ${line.text}`);

test("only what changed is marked", () => {
  assert.deepEqual(short("a\nb\nc\n", "a\nB\nc\nd\n"), [" 1 a", "-2 b", "+2 B", " 3 c", "+4 d"]);
  assert.deepEqual(short("a\nb", "a\nb"), [" 1 a", " 2 b"]);
});

test("a diff can always be turned back into both texts", () => {
  const before = "x\ny\nx\nz\nx\ny";
  const after = "y\nx\nx\nq\ny\nz";
  const lines = diffLines(before, after);
  const without = (kind: string) => lines.filter((line) => line.kind !== kind).map((line) => line.text).join("\n");
  assert.equal(without("added"), before);
  assert.equal(without("removed"), after);
});

test("unchanged lines far from a change are folded away", () => {
  const before = Array.from({ length: 20 }, (_, i) => `line ${i}`);
  const after = before.with(10, "new");
  const parts = fold(diffLines(before.join("\n"), after.join("\n")), 2);
  assert.deepEqual(
    parts.map((part) => [part.hidden, part.lines.length]),
    [[true, 8], [false, 6], [true, 7]],
  );
  const near = fold(diffLines("a\nb\nc", "a\nb\nC"), 1);
  assert.equal(near.some((part) => part.hidden), false); // one line isn't worth hiding
});

test("a line keeps all its characters when it is colored", () => {
  const line = `    return "a # b" if x else None  # not "text"`;
  const parts = tokens(line);
  assert.equal(parts.map((part) => part.text).join(""), line);
  assert.deepEqual(
    parts.filter((part) => part.kind !== "plain").map((part) => part.kind),
    ["word", "text", "word", "word", "word", "comment"],
  );
});
