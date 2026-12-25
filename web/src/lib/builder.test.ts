import assert from "node:assert/strict";
import { test } from "node:test";
import { readStream } from "./builder.ts";

const line = (content: string, finish: string | null = null) =>
  `data: ${JSON.stringify({ choices: [{ delta: { content }, finish_reason: finish }] })}\n\n`;
const PRICE = 'data: {"choices":[],"usage":{"cost":0.001}}\n\ndata: [DONE]\n\n';

/** The same bytes, cut into pieces of a given size. */
function pieces(text: string, size: number): ReadableStream<Uint8Array> {
  const bytes = new TextEncoder().encode(text);
  return new ReadableStream({
    start(out) {
      for (let at = 0; at < bytes.length; at += size) out.enqueue(bytes.slice(at, at + size));
      out.close();
    },
  });
}

test("an answer is put together wherever its pieces end", async () => {
  const sent = line("I défend ") + line("my höme.") + line("", "stop") + PRICE;
  for (const size of [1, 7, 10_000]) {
    const seen: string[] = [];
    const reply = await readStream(pieces(sent, size), (text) => seen.push(text));
    assert.deepEqual(reply, { text: "I défend my höme.", truncated: false });
    assert.deepEqual(seen, ["I défend ", "I défend my höme."]);
  }
});

test("an answer that is too long says so, and one that breaks off is an error", async () => {
  const cut = await readStream(pieces(line("abc", "length") + PRICE, 50), () => {});
  assert.equal(cut.truncated, true);
  await assert.rejects(readStream(pieces(line("abc"), 50), () => {}), /in the middle/);
});
