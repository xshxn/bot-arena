/** Ask a model for a bot and pass its answer on while it is being written. */
import { MAX_OUTPUT_TOKENS } from "./limits.ts";
import prompt from "./prompt.json" with { type: "json" };

/** The models a visitor can choose. */
export const MODELS = ["claude-haiku-5-5", "gpt-6-luna", "qwen3.8-flash", "glm-5.3-flash"];
/** How long they think first. Left to themselves, some think until the limit and never answer. */
const EFFORT = "low";
const LONGEST = 180_000; // milliseconds
const BUNDLE = 2_048; // bytes; about ten pieces
const ROOM = 16_384;
const TAIL = 4_096; // characters at the end of an answer that surely contain its price

export type Message = { role: "system" | "user" | "assistant"; content: string };

/** The same conversation as in the arena, plus what the visitor wants. */
export function firstMessages(idea: string): Message[] {
  // A function as the second argument, because "$&" in a plain text would have a special meaning.
  const wish = idea ? `\n\n${prompt.wish.replace("{idea}", () => idea)}` : "";
  return [
    { role: "system", content: prompt.system },
    { role: "user", content: prompt.start + wish },
  ];
}

export function fixMessages(idea: string, reply: string, problem: string): Message[] {
  return [
    ...firstMessages(idea),
    { role: "assistant", content: reply },
    { role: "user", content: `${problem}\n\n${prompt.retry}` },
  ];
}

export type Lost = { idea: string; code: string; notes: string; report: string; hint: string };

/** Asks for a better version of a bot that lost. Like in the arena, every improvement is a new
 *  conversation, so the notes are all the model knows about earlier ones. */
export function improveMessages({ idea, code, notes, report, hint }: Lost): Message[] {
  const parts = [
    prompt.rules,
    `# Your bot\n\n\`\`\`python\n${code}\n\`\`\``,
    idea && prompt.wish.replace("{idea}", () => idea),
    notes && `# Your notes on earlier changes\n\n${notes}`,
    `# The match it lost\n\n${report}`,
    prompt.improve,
    hint && prompt.hint.replace("{hint}", () => hint),
  ];
  return [
    { role: "system", content: prompt.system },
    { role: "user", content: parts.filter(Boolean).join("\n\n") },
  ];
}

export function repairMessages(lost: Lost, reply: string, problem: string): Message[] {
  return [
    ...improveMessages(lost),
    { role: "assistant", content: reply },
    { role: "user", content: `${problem}\n\n${prompt.retry}` },
  ];
}

export async function askModel(
  url: string,
  apiKey: string,
  model: string,
  messages: Message[],
): Promise<Response> {
  return fetch(`${url}/chat/completions`, {
    method: "POST",
    headers: { "content-type": "application/json", authorization: `Bearer ${apiKey}` },
    signal: AbortSignal.timeout(LONGEST),
    body: JSON.stringify({
      model,
      messages,
      max_tokens: MAX_OUTPUT_TOKENS,
      reasoning_effort: EFFORT,
      stream: true,
      stream_options: { include_usage: true }, // sends the price with the last piece
    }),
  });
}

/** Passes everything on untouched and reads the price at the end. An answer comes in thousands of tiny
 *  pieces, and waking up for each would take far more computing time than the free plan allows. So
 *  they travel in small bundles, which still arrive several times a second. */
export function passOn(
  answer: ReadableStream<Uint8Array>,
  onEnd: (dollars: number | null) => Promise<void>,
): ReadableStream<Uint8Array> {
  const reader = answer.getReader({ mode: "byob" });
  const decoder = new TextDecoder();
  let end = "";
  return new ReadableStream({
    async pull(out) {
      const { done, value } = await reader.readAtLeast(BUNDLE, new Uint8Array(ROOM));
      if (value?.length) {
        end = (end + decoder.decode(value.subarray(-TAIL))).slice(-TAIL);
        out.enqueue(value);
      }
      if (done) {
        await onEnd(findPrice(end));
        out.close();
      }
    },
    cancel: (why) => reader.cancel(why),
  });
}

export function findPrice(end: string): number | null {
  const found = [...end.matchAll(/"cost":\s*"?(\d[\d.]*(?:e-?\d+)?)/gi)].at(-1);
  const dollars = found ? Number(found[1]) : Number.NaN;
  return Number.isFinite(dollars) ? dollars : null;
}
