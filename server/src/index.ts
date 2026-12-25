/** The website's server. It hands out the pages, and it has bots written for visitors:
 *
 *    GET  /api/me             how many bots this visitor has left
 *    POST /api/bots           have a new bot written; the answer arrives while the model writes
 *    POST /api/bots/<id>/fix  tell the model what was wrong with it and let it try again
 *    POST /api/bots/<id>/improve  show the model a match it lost and have it write a better one
 *
 *  Its real job is saying no: the key for the models costs money, and this address is public.
 *  Bots are never run here. That happens in the visitor's own browser. */
import {
  BOTS_PER_VISITOR,
  botsLeft,
  claimBot,
  claimFix,
  claimImprovement,
  claimRepair,
  hasBudget,
  reserve,
  returnBot,
  returnImprovement,
  settle,
  today,
} from "./limits.ts";
import {
  askModel,
  firstMessages,
  fixMessages,
  improveMessages,
  type Message,
  MODELS,
  repairMessages,
  watchPrice,
} from "./model.ts";
import { isPerson } from "./turnstile.ts";
import { newVisitor, readVisitor, scramble } from "./visitor.ts";

export type Env = {
  DB: D1Database;
  ASSETS: { fetch(request: Request): Promise<Response> };
  MODEL_URL: string;
  DAILY_BUDGET: string; // dollars; 0 switches new bots off
  TURNSTILE_SITEKEY: string;
  TURNSTILE_HOSTNAMES: string;
  TURNSTILE_SECRET: string;
  OPENCODE_API_KEY: string;
  COOKIE_KEY: string;
};

const MAX_BODY = 60_000; // bytes
const MAX_IDEA = 500; // characters
const MAX_REPLY = 40_000;
const MAX_PROBLEM = 1_500;
const MAX_CODE = 40_000;
const MAX_REPORT = 5_000;
const MAX_NOTES = 4_000;
const MAX_HINT = 300;

/** A refusal, in words for the visitor. */
class Refusal extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const { pathname } = new URL(request.url);
    if (!pathname.startsWith("/api/")) return env.ASSETS.fetch(request);
    try {
      if (request.method === "GET" && pathname === "/api/me") return await me(request, env);
      if (request.method === "POST" && pathname === "/api/bots") return await create(request, env);
      const fixing = pathname.match(/^\/api\/bots\/([0-9a-f-]{36})\/fix$/);
      if (request.method === "POST" && fixing) return await fix(request, env, fixing[1]);
      const improving = pathname.match(/^\/api\/bots\/([0-9a-f-]{36})\/improve$/);
      if (request.method === "POST" && improving) return await improve(request, env, improving[1]);
      throw new Refusal(404, "There is nothing here.");
    } catch (error) {
      if (error instanceof Refusal) return json({ error: error.message }, error.status);
      console.error(JSON.stringify({ event: "crash", path: pathname, error: String(error) }));
      return json({ error: "Something went wrong on our side. Try again in a moment." }, 500);
    }
  },
};

async function me(request: Request, env: Env): Promise<Response> {
  const visitor = await readVisitor(request, env.COOKIE_KEY);
  const [left, open] = await Promise.all([
    visitor ? botsLeft(env.DB, visitor) : BOTS_PER_VISITOR,
    hasBudget(env.DB, today(), budget(env)),
  ]);
  const answer = json({ left, limit: BOTS_PER_VISITOR, open, sitekey: env.TURNSTILE_SITEKEY });
  if (!visitor) {
    const https = new URL(request.url).protocol === "https:";
    answer.headers.set("set-cookie", await newVisitor(env.COOKIE_KEY, https));
  }
  return answer;
}

async function create(request: Request, env: Env): Promise<Response> {
  const { visitor, body } = await open(request, env);
  const model = field(body, "model", 50);
  if (!MODELS.includes(model)) throw new Refusal(400, "Choose one of the models.");
  const idea = field(body, "idea", MAX_IDEA);

  const address = request.headers.get("cf-connecting-ip") ?? "unknown";
  const token = field(body, "token", 2048);
  if (!(await isPerson(token, address, env.TURNSTILE_SECRET, env.TURNSTILE_HOSTNAMES))) {
    throw new Refusal(403, "The check that you're a person didn't work. Reload the page and try again.");
  }

  const day = today();
  const id = crypto.randomUUID();
  const network = await scramble(address, day, env.COOKIE_KEY);
  if (!(await claimBot(env.DB, { id, visitor, network, day, model }))) {
    throw (await botsLeft(env.DB, visitor)) === 0
      ? new Refusal(429, `You have used all ${BOTS_PER_VISITOR} of your bots.`)
      : new Refusal(429, "Too many bots were made from your internet connection today. Come back tomorrow.");
  }
  try {
    return await write(env, id, day, model, firstMessages(idea));
  } catch (error) {
    await returnBot(env.DB, id); // it never got written, so it doesn't count
    throw error;
  }
}

async function fix(request: Request, env: Env, id: string): Promise<Response> {
  const { visitor, body } = await open(request, env);
  const idea = field(body, "idea", MAX_IDEA);
  const reply = field(body, "reply", MAX_REPLY) || "(no answer)";
  const problem = field(body, "problem", MAX_PROBLEM);
  if (!problem) throw new Refusal(400, "Say what is wrong with the bot.");
  const model = await claimFix(env.DB, id, visitor);
  if (!model) throw new Refusal(403, "This bot can't be fixed any more.");
  return write(env, id, today(), model, fixMessages(idea, reply, problem));
}

/** With a problem, this is the second attempt at the improvement that came before. */
async function improve(request: Request, env: Env, id: string): Promise<Response> {
  const { visitor, body } = await open(request, env);
  const lost = {
    idea: field(body, "idea", MAX_IDEA),
    code: field(body, "code", MAX_CODE),
    notes: field(body, "notes", MAX_NOTES),
    report: field(body, "report", MAX_REPORT),
    hint: field(body, "hint", MAX_HINT),
  };
  const problem = field(body, "problem", MAX_PROBLEM);
  const reply = field(body, "reply", MAX_REPLY) || "(no answer)";
  if (!lost.code || !lost.report) throw new Refusal(400, "Send the bot and the match it lost.");

  const claimed = await (problem ? claimRepair : claimImprovement)(env.DB, id, visitor);
  if (!claimed) throw new Refusal(403, "This bot can't be improved any more.");
  const messages = problem ? repairMessages(lost, reply, problem) : improveMessages(lost);
  try {
    const answer = await write(env, id, today(), claimed.model, messages);
    answer.headers.set("x-left", String(claimed.left));
    return answer;
  } catch (error) {
    if (!problem) await returnImprovement(env.DB, id);
    throw error;
  }
}

/** Send one request to a model, within the budget, and pass on the answer. */
async function write(env: Env, bot: string, day: string, model: string, messages: Message[]): Promise<Response> {
  const request = await reserve(env.DB, bot, day, budget(env));
  if (request === null) {
    throw new Refusal(503, "Today's budget for new bots is used up. It starts again at midnight UTC.");
  }
  let answer: Response;
  try {
    answer = await askModel(env.MODEL_URL, env.OPENCODE_API_KEY, model, messages);
  } catch (error) {
    // It may have been charged, so the money stays set aside.
    console.error(JSON.stringify({ event: "model unreachable", model, error: String(error) }));
    throw new Refusal(502, "The model didn't answer. Try again in a moment.");
  }
  if (!answer.ok || !answer.body) {
    await answer.body?.cancel();
    await settle(env.DB, request, 0);
    console.error(JSON.stringify({ event: "model refused", model, status: answer.status }));
    throw new Refusal(502, "The model is busy. Try again in a moment.");
  }
  const watched = answer.body.pipeThrough(
    watchPrice(async (dollars) => {
      console.log(JSON.stringify({ event: "bot written", bot, model, dollars }));
      if (dollars !== null) await settle(env.DB, request, dollars);
    }),
  );
  return new Response(watched, {
    headers: { "content-type": "text/event-stream", "cache-control": "no-store", "x-bot": bot },
  });
}

/** What every request that costs money has to pass first. */
async function open(request: Request, env: Env): Promise<{ visitor: string; body: Record<string, unknown> }> {
  // Other websites could make a visitor's browser send requests here.
  if (request.headers.get("origin") !== new URL(request.url).origin) throw new Refusal(403, "Use our own page for this.");
  const visitor = await readVisitor(request, env.COOKIE_KEY);
  if (!visitor) throw new Refusal(403, "This needs cookies. Allow them, reload the page and try again.");
  return { visitor, body: await readBody(request) };
}

async function readBody(request: Request): Promise<Record<string, unknown>> {
  const pieces: Uint8Array[] = [];
  let size = 0;
  for await (const piece of request.body ?? []) {
    size += piece.length; // counted while it arrives, because a sender can lie about the length
    if (size > MAX_BODY) throw new Refusal(413, "That's too long.");
    pieces.push(piece);
  }
  try {
    const decoder = new TextDecoder();
    const text = pieces.map((piece) => decoder.decode(piece, { stream: true })).join("");
    const body: unknown = JSON.parse(text);
    if (body && typeof body === "object") return body as Record<string, unknown>;
  } catch {}
  throw new Refusal(400, "That request can't be read.");
}

function field(body: Record<string, unknown>, name: string, longest: number): string {
  const value = body[name] ?? "";
  if (typeof value !== "string") throw new Refusal(400, `"${name}" must be text.`);
  if (value.length > longest) throw new Refusal(413, `"${name}" is too long.`);
  return value.trim();
}

/** Anything that isn't a clear amount means no budget. */
function budget(env: Env): number {
  const dollars = Number.parseFloat(env.DAILY_BUDGET);
  return Number.isFinite(dollars) ? dollars : 0;
}

function json(value: unknown, status = 200): Response {
  return Response.json(value, { status, headers: { "cache-control": "no-store" } });
}
