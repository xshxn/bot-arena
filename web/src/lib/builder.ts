/** Has bots written by the server, and keeps the finished ones in this browser. */

export type Me = { left: number; limit: number; open: boolean; sitekey: string };

export type MyBot = {
  id: string;
  name: string;
  model: string;
  idea: string;
  strategy: string;
  code: string;
  works: boolean; // it passed the test against the example bot
  // Bots from before they could be improved have none of these.
  version?: number; // 1 if missing
  change?: string; // what the latest version does differently
  notes?: string[]; // one for every version after the first, for the model
  left?: number; // improvements; the server keeps the real count
};

export const IMPROVEMENTS = 3; // for each bot; the server enforces it
const SHELF = "bot-arena-bots";

export function loadBots(): MyBot[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(SHELF) ?? "[]");
    if (!Array.isArray(saved)) return [];
    const keys = ["id", "name", "model", "idea", "strategy", "code"];
    return saved.filter((bot) => bot && keys.every((key) => typeof bot[key] === "string"));
  } catch {
    return []; // unreadable, or storage is switched off
  }
}

/** False if the browser refuses to save. */
export function saveBots(bots: MyBot[]): boolean {
  try {
    localStorage.setItem(SHELF, JSON.stringify(bots));
    return true;
  } catch {
    return false;
  }
}

export async function askMe(): Promise<Me> {
  const answer = await fetch("/api/me");
  if (!answer.ok || !answer.headers.get("content-type")?.includes("json")) throw new Error("no server");
  return answer.json();
}

/** Called with the answer so far. While that's empty, with the end of what the model is thinking. */
export type OnText = (text: string, thoughts: string) => void;
const THOUGHTS = 1_500; // characters; showing all of them would slow down a phone

export type Reply = { bot: string; text: string; truncated: boolean; left: number | null };

export async function writeBot(path: string, body: Record<string, string>, onText: OnText): Promise<Reply> {
  const answer = await fetch(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!answer.ok || !answer.body) {
    const why = await answer.json().catch(() => null);
    throw new Error(why?.error ?? "The server didn't answer. Try again in a moment.");
  }
  const left = answer.headers.get("x-left");
  return {
    bot: answer.headers.get("x-bot") ?? "",
    left: left === null ? null : Number(left),
    ...(await readStream(answer.body, onText)),
  };
}

/** Puts together an answer that arrives piece by piece: lines that start with "data: ". A piece can
 *  end anywhere, also in the middle of a line or of a letter. */
export async function readStream(
  body: ReadableStream<Uint8Array>,
  onText: OnText,
): Promise<{ text: string; truncated: boolean }> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let text = "";
  let thoughts = "";
  let rest = "";
  let finish: string | null = null;
  for (;;) {
    const { done, value } = await reader.read();
    const lines = (rest + decoder.decode(value, { stream: !done })).split("\n");
    rest = done ? "" : (lines.pop() ?? "");
    for (const line of lines) {
      if (!line.startsWith("data:") || line.includes("[DONE]")) continue;
      const choice = JSON.parse(line.slice(5)).choices?.[0];
      finish = choice?.finish_reason ?? finish;
      if (choice?.delta?.content) {
        text += choice.delta.content;
        onText(text, "");
      } else if (!text) {
        const thought = choice?.delta?.reasoning_content ?? choice?.delta?.reasoning;
        if (typeof thought !== "string" || !thought) continue;
        thoughts = (thoughts + thought).slice(-THOUGHTS);
        onText("", thoughts);
      }
    }
    if (done) break;
  }
  if (finish === null) throw new Error("The model stopped in the middle of its answer.");
  return { text, truncated: finish === "length" };
}
