import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { afterEach, beforeEach, test } from "node:test";
import server, { type Env } from "./index.ts";
import { RESERVED } from "./limits.ts";
import { findPrice, MODELS } from "./model.ts";
import { network } from "./visitor.ts";

const SITE = "https://arena.test";
const realFetch = globalThis.fetch;

// Cloudflare's name for something Node calls differently.
Object.assign(ReadableStreamBYOBReader.prototype, {
  readAtLeast(this: { read: (view: Uint8Array, more: object) => unknown }, min: number, view: Uint8Array) {
    return this.read(view, { min });
  },
});

/** The few methods of Cloudflare's database that we use, on top of the SQLite in Node. */
function database() {
  const sqlite = new DatabaseSync(":memory:");
  const migrations = join(import.meta.dirname, "../migrations");
  for (const name of readdirSync(migrations).sort()) sqlite.exec(readFileSync(join(migrations, name), "utf8"));
  const prepare = (sql: string, values: (string | number)[] = []) => ({
    bind: (...given: (string | number)[]) => prepare(sql, given),
    first: async () => sqlite.prepare(sql).get(...values) ?? null,
    run: async () => ({ meta: { changes: Number(sqlite.prepare(sql).run(...values).changes) } }),
  });
  return { sqlite, DB: { prepare } as unknown as D1Database };
}

let env: Env;
let sqlite: DatabaseSync;
let sent: { url: string; body: string; headers: Headers }[];
let modelAnswer: () => Response;
let person: Record<string, unknown>;

const STREAM = [
  'data: {"choices":[{"delta":{"content":"I wait."}}]}\n\n',
  `data: {"choices":[{"delta":{"content":"${"x".repeat(5000)}"},"finish_reason":"stop"}]}\n\n`,
  'data: {"choices":[],"usage":{"prompt_tokens":1900,"completion_tokens":900,"cost":0.0011}}\n\n',
  "data: [DONE]\n\n",
];

const stream = (pieces: string[]) =>
  new Response(
    new ReadableStream({
      type: "bytes", // like what really arrives
      start(out) {
        for (const piece of pieces) out.enqueue(new TextEncoder().encode(piece));
        out.close();
      },
    }),
  );

beforeEach(() => {
  const db = database();
  sqlite = db.sqlite;
  sent = [];
  modelAnswer = () => stream(STREAM);
  person = { success: true, hostname: "arena.test", action: "create-bot" };
  env = {
    DB: db.DB,
    ASSETS: { fetch: async () => new Response("a page") },
    MODEL_URL: "https://models.test/v1",
    DAILY_BUDGET: "0.25",
    TURNSTILE_SITEKEY: "site-key",
    TURNSTILE_HOSTNAMES: "arena.test",
    TURNSTILE_SECRET: "turnstile-secret",
    OPENCODE_API_KEY: "model-secret",
    COOKIE_KEY: "cookie-secret",
  };
  globalThis.fetch = async (url, init) => {
    sent.push({ url: String(url), body: String(init?.body), headers: new Headers(init?.headers) });
    return String(url).includes("siteverify") ? Response.json(person) : modelAnswer();
  };
});
afterEach(() => {
  globalThis.fetch = realFetch;
});

async function visit(address = "1.2.3.4") {
  const answer = await server.fetch(new Request(`${SITE}/api/me`), env);
  const cookie = answer.headers.get("set-cookie")?.split(";")[0] ?? "";
  const post = (path: string, body: unknown, headers: Record<string, string> = {}) =>
    server.fetch(
      new Request(SITE + path, {
        method: "POST",
        body: typeof body === "string" ? body : JSON.stringify(body),
        headers: { origin: SITE, cookie, "cf-connecting-ip": address, ...headers },
      }),
      env,
    );
  const create = (more = {}, headers = {}) =>
    post("/api/bots", { model: "gpt-6-luna", idea: "Guard my home.", token: "t", ...more }, headers);
  return { answer, cookie, post, create };
}

const count = (table: string) => Number(sqlite.prepare(`SELECT count(*) AS n FROM ${table}`).get()?.n);
const spent = () => Number(sqlite.prepare("SELECT total(dollars) AS n FROM requests").get()?.n);
const requestsToModel = () => sent.filter(({ url }) => url.startsWith("https://models.test"));

test("a new visitor gets a cookie and six bots", async () => {
  const { answer } = await visit();
  assert.deepEqual(await answer.json(), { left: 6, limit: 6, open: true, sitekey: "site-key" });
  const cookie = answer.headers.get("set-cookie") ?? "";
  assert.match(cookie, /HttpOnly; SameSite=Strict; Secure/);
});

test("the model's answer is passed on, and its real price is counted", async () => {
  const { create, cookie } = await visit();
  const answer = await create();
  assert.equal(answer.status, 200);
  assert.equal(await answer.text(), STREAM.join(""));
  assert.equal(spent(), 0.0011);

  const { body, headers } = requestsToModel()[0];
  const asked = JSON.parse(body);
  assert.equal(headers.get("authorization"), "Bearer model-secret");
  assert.equal(asked.model, "gpt-6-luna");
  assert.match(asked.messages[1].content, /<description>\nGuard my home\.\n<\/description>/);

  const again = await server.fetch(new Request(`${SITE}/api/me`, { headers: { cookie } }), env);
  assert.equal(((await again.json()) as { left: number }).left, 5);
});

test("nothing about the visitor or their idea is stored", async () => {
  const { create } = await visit("203.0.113.77");
  await (await create({ idea: "My secret plan" })).text();
  const stored = JSON.stringify([
    sqlite.prepare("SELECT * FROM bots").all(),
    sqlite.prepare("SELECT * FROM requests").all(),
  ]);
  assert.ok(!stored.includes("203.0.113.77") && !stored.includes("secret plan"));
});

test("a visitor gets six bots, even when asking for twenty at once", async () => {
  const { create } = await visit();
  const answers = await Promise.all(Array.from({ length: 20 }, () => create()));
  assert.equal(answers.filter((answer) => answer.status === 200).length, 6);
  const refused = answers.find((answer) => answer.status === 429);
  assert.match(await (refused as Response).text(), /all 6 of your bots/);
  assert.equal(requestsToModel().length, 6);
});

test("clearing cookies runs into the limit for the internet connection", async () => {
  env.DAILY_BUDGET = "5"; // so that this isn't what stops them
  for (let i = 0; i < 20; i++) assert.equal((await (await visit()).create()).status, 200);
  const refused = await (await visit()).create();
  assert.equal(refused.status, 429);
  assert.match(await refused.text(), /internet connection/);
  assert.equal((await (await visit("5.6.7.8")).create()).status, 200);
});

test("the daily budget holds for requests that arrive together", async () => {
  env.DAILY_BUDGET = String(RESERVED * 3.5);
  modelAnswer = () => new Response(new ReadableStream({ type: "bytes" })); // still being written
  const visitors = await Promise.all([1, 2, 3, 4, 5, 6].map((n) => visit(`9.9.9.${n}`)));
  const answers = await Promise.all(visitors.map(({ create }) => create()));
  assert.equal(answers.filter((answer) => answer.status === 200).length, 3);
  assert.equal(answers.filter((answer) => answer.status === 503).length, 3);
  assert.equal(count("bots"), 3); // a refusal doesn't cost the visitor a bot
});

test("a budget of zero, or one that isn't a number, switches new bots off", async () => {
  for (const amount of ["0", "", "lots"]) {
    env.DAILY_BUDGET = amount;
    const { answer, create } = await visit();
    assert.equal(((await answer.json()) as { open: boolean }).open, false);
    assert.equal((await create()).status, 503);
  }
  assert.equal(requestsToModel().length, 0);
});

test("pausing stops everything that costs money, until it is switched on again", async () => {
  const { post, path } = await madeBot();
  const before = requestsToModel().length;
  sqlite.exec("INSERT INTO pause (id, since) VALUES (1, 'now')");
  const { answer, create } = await visit("7.7.7.7");
  assert.equal(((await answer.json()) as { open: boolean }).open, false);
  assert.equal((await create()).status, 503);
  assert.equal((await post(path, LOST)).status, 503);
  assert.equal(requestsToModel().length, before);
  assert.equal(count("bots"), 1); // nobody lost a bot because of it

  sqlite.exec("DELETE FROM pause");
  assert.equal((await create()).status, 200);
  assert.equal((await post(path, LOST)).headers.get("x-left"), "2");
});

test("a bot is given back when the model refuses", async () => {
  modelAnswer = () => new Response("quota", { status: 429 });
  const { create } = await visit();
  assert.equal((await create()).status, 502);
  assert.equal(count("bots"), 0);
  assert.equal(spent(), 0);
});

test("an answer that breaks off counts with the full amount set aside", async () => {
  const { create } = await visit();
  await (await create()).body?.cancel();
  assert.equal(spent(), RESERVED);
});

test("the answer arrives while the model is still writing", async () => {
  let model: ReadableByteStreamController;
  modelAnswer = () => new Response(new ReadableStream({ type: "bytes", start: (out) => void (model = out) }));
  const { create } = await visit();
  const reader = (await create()).body?.getReader();
  model!.enqueue(new Uint8Array(3_000));
  assert.equal((await reader?.read())?.value?.length, 3_000);
});

test("a very long answer is passed on whole, and its price is still found", async () => {
  const thoughts = Array.from({ length: 9_000 }, (_, i) => `data: {"choices":[{"delta":{"reasoning_content":"${i}"}}]}\n\n`);
  modelAnswer = () => stream([...thoughts, ...STREAM]);
  const { create } = await visit();
  assert.equal(await (await create()).text(), [...thoughts, ...STREAM].join(""));
  assert.equal(spent(), 0.0011);
});

test("every model on the list can be chosen, and none thinks for long", async () => {
  const { create } = await visit();
  for (const model of MODELS) assert.equal((await create({ model })).status, 200);
  const asked = requestsToModel().map(({ body }) => JSON.parse(body));
  assert.deepEqual(asked.map(({ model }) => model), MODELS);
  assert.ok(asked.every((body) => body.reasoning_effort === "low"));
});

test("a bot can be fixed twice, only by its visitor", async () => {
  const mine = await visit();
  const other = await visit();
  const made = await mine.create();
  await made.text();
  const path = `/api/bots/${made.headers.get("x-bot")}/fix`;
  const body = { idea: "Guard my home.", reply: "my old bot", problem: "It crashed." };
  assert.equal((await other.post(path, body)).status, 403);
  assert.equal((await mine.post(path, body)).status, 200);
  assert.equal((await mine.post(path, body)).status, 200);
  assert.equal((await mine.post(path, body)).status, 403);

  const { messages } = JSON.parse(requestsToModel()[1].body);
  assert.deepEqual(messages.map((m: { role: string }) => m.role), ["system", "user", "assistant", "user"]);
  assert.match(messages[3].content, /^It crashed\.\n\nFind the cause/);
});

const LOST = { idea: "Guard my home.", code: "def act(obs): ...", report: "You lost 10-90.", hint: "Be $& brave.", notes: "" };

async function madeBot() {
  const visitor = await visit();
  const made = await visitor.create();
  await made.text();
  return { ...visitor, path: `/api/bots/${made.headers.get("x-bot")}/improve` };
}

test("a bot that lost can be improved three times, only by its visitor", async () => {
  const { post, path } = await madeBot();
  const other = await visit();
  assert.equal((await other.post(path, LOST)).status, 403);
  for (const left of ["2", "1", "0"]) {
    const answer = await post(path, LOST);
    assert.equal(answer.status, 200);
    assert.equal(answer.headers.get("x-left"), left);
    await answer.text();
  }
  assert.equal((await post(path, LOST)).status, 403);
  assert.equal(requestsToModel().length, 4);
  assert.equal(count("bots"), 1); // it doesn't use up another bot
});

test("three improvements stay three when they are asked for all at once", async () => {
  const { post, path } = await madeBot();
  const answers = await Promise.all(Array.from({ length: 15 }, () => post(path, LOST)));
  assert.equal(answers.filter((answer) => answer.status === 200).length, 3);
});

test("the model sees its bot, the report and the suggestion", async () => {
  const { post, path } = await madeBot();
  await (await post(path, { ...LOST, notes: "v2: ran faster." })).text();
  const [system, user] = JSON.parse(requestsToModel()[1].body).messages;
  assert.equal(system.role, "system");
  const order = ["Game Rules", "def act(obs): ...", "Guard my home.", "v2: ran faster.", "You lost 10-90.", "Hypothesis:", "Be $& brave."];
  const places = order.map((text) => user.content.indexOf(text));
  assert.ok(places[0] > 0);
  assert.deepEqual(places, [...places].sort((a, b) => a - b));
});

test("an improvement that doesn't work gets one second attempt", async () => {
  const { post, path } = await madeBot();
  const again = { ...LOST, reply: "my new bot", problem: "It crashed." };
  assert.equal((await post(path, again)).status, 403); // nothing to repair yet
  assert.equal((await post(path, LOST)).status, 200);
  const second = await post(path, again);
  assert.equal(second.headers.get("x-left"), "2");
  assert.equal((await post(path, again)).status, 403);
  const { messages } = JSON.parse(requestsToModel()[2].body);
  assert.equal(messages[2].content, "my new bot");
  assert.match(messages[3].content, /^It crashed\./);
});

test("an improvement is given back when the model refuses", async () => {
  const { post, path } = await madeBot();
  modelAnswer = () => new Response("quota", { status: 429 });
  for (let i = 0; i < 5; i++) assert.equal((await post(path, LOST)).status, 502);
  assert.equal((await post(path, { ...LOST, problem: "It crashed." })).status, 403);
  modelAnswer = () => stream(STREAM);
  assert.equal((await post(path, LOST)).headers.get("x-left"), "2");
});

test("improvements respect the budget and need a bot and a report", async () => {
  const { post, path } = await madeBot();
  assert.equal((await post(path, { ...LOST, code: "" })).status, 400);
  assert.equal((await post(path, { ...LOST, report: "" })).status, 400);
  assert.equal((await post(path, { ...LOST, hint: "x".repeat(301) })).status, 413);
  assert.equal((await post(path, LOST, { origin: "https://evil.test" })).status, 403);
  env.DAILY_BUDGET = "0";
  assert.equal((await post(path, LOST)).status, 503);
  env.DAILY_BUDGET = "0.25";
  assert.equal((await post(path, LOST)).headers.get("x-left"), "2");
});

test("requests that don't come from our page are refused before they cost anything", async () => {
  const { create, post, cookie } = await visit();
  const forged = cookie.replace(/.$/, (last) => (last === "0" ? "1" : "0"));
  assert.equal((await create({}, { origin: "https://evil.test" })).status, 403);
  assert.equal((await create({}, { cookie: "" })).status, 403);
  assert.equal((await create({}, { cookie: forged })).status, 403);
  assert.equal((await create({ model: "an-expensive-one" })).status, 400);
  assert.equal((await create({ idea: "x".repeat(501) })).status, 413);
  assert.equal((await create({ idea: 7 })).status, 400);
  assert.equal((await post("/api/bots", "x".repeat(70_000))).status, 413);
  assert.equal((await post("/api/bots", "not json")).status, 400);
  assert.equal((await post("/api/other", {})).status, 404);
  assert.equal(requestsToModel().length, 0);
});

test("the check for people must succeed, for our site and for this action", async () => {
  const { create } = await visit();
  for (const answer of [
    { success: false },
    { ...person, hostname: "elsewhere.test" },
    { ...person, action: "login" },
    { success: true, hostname: "example.com" }, // from Cloudflare's test keys
  ]) {
    person = answer;
    assert.equal((await create()).status, 403);
  }
  assert.equal((await create({ token: "" })).status, 403);
  assert.equal(count("bots"), 0);
});

test("everything else is the website", async () => {
  assert.equal(await (await server.fetch(new Request(`${SITE}/play/`), env)).text(), "a page");
});

test("prices and network addresses are read correctly", () => {
  assert.equal(findPrice('"cost":0.1 ... "cost": 1.1e-05}'), 0.000011);
  assert.equal(findPrice("no price"), null);
  assert.equal(network("1.2.3.4"), "1.2.3.4");
  assert.equal(network("2001:0db8:1:2:3:4:5:6"), "2001:db8:1:2");
  assert.equal(network("2001:db8::1"), "2001:db8:0:0");
});
