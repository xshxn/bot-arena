import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { allFlips, asExtreme } from "./luck.ts";

test("every combination of signs is there once", () => {
  assert.deepEqual(
    allFlips([3, 1]).map((flip) => flip.total),
    [4, -2, 2, -4],
  );
  assert.equal(asExtreme(allFlips([3, 1])), 2);
  assert.equal(asExtreme(allFlips([5, -5])), 4); // a total of zero can't be beaten
});

test("the website agrees with the analysis in Python", () => {
  const file = new URL("../../../docs/experiments/results.json", import.meta.url);
  const { against_control } = JSON.parse(readFileSync(file, "utf8"));
  for (const name of ["strict", "no-reports"]) {
    const { differences, chance } = against_control[name];
    const flips = allFlips(differences);
    assert.equal(asExtreme(flips) / flips.length, chance);
  }
});
