/** Who may have a bot written, and how much that may cost.
 *
 *  Every limit is checked and used up in a single database statement. Checking first and writing
 *  afterwards would leave a gap, and a hundred requests at once would all slip through it. */

export const BOTS_PER_VISITOR = 6;
export const BOTS_PER_NETWORK = 20; // a day; more than one visitor, because schools and offices share
export const REQUESTS_PER_BOT = 3; // the first attempt and two fixes
export const IMPROVEMENTS_PER_BOT = 3;
export const REPAIRS_PER_IMPROVEMENT = 1; // when the new version doesn't work

export const MAX_OUTPUT_TOKENS = 12_000; // includes thinking
/** The most one request can cost, in dollars. It is set aside before sending, so the daily budget
 *  holds even if many requests run at the same time. It assumes the highest prices of all models:
 *  12,000 tokens out at $0.50 per million are $0.006. The rest covers the prompt: a visitor can send
 *  60,000 bytes, which are at most 60,000 tokens at $0.20 per million, and we add about 2,500. */
export const RESERVED = 0.019;

export const today = () => new Date().toISOString().slice(0, 10);

export async function botsLeft(db: D1Database, visitor: string): Promise<number> {
  const row = await db
    .prepare("SELECT count(*) AS used FROM bots WHERE visitor = ?1")
    .bind(visitor)
    .first<{ used: number }>();
  return Math.max(0, BOTS_PER_VISITOR - (row?.used ?? 0));
}

/** Whether a new request to a model would be let through: not paused, and enough money left today. */
export async function hasBudget(db: D1Database, day: string, limit: number): Promise<boolean> {
  const row = await db
    .prepare(
      `SELECT coalesce(sum(dollars), 0) AS spent, EXISTS (SELECT 1 FROM pause) AS paused
       FROM requests WHERE day = ?1`,
    )
    .bind(day)
    .first<{ spent: number; paused: number }>();
  return !row?.paused && (row?.spent ?? 0) + RESERVED <= limit;
}

export type NewBot = { id: string; visitor: string; network: string; day: string; model: string };

/** Use up one of the visitor's bots. False if a limit is reached. */
export async function claimBot(db: D1Database, bot: NewBot): Promise<boolean> {
  const { meta } = await db
    .prepare(
      `INSERT INTO bots (id, visitor, network, day, model)
       SELECT ?1, ?2, ?3, ?4, ?5
       WHERE (SELECT count(*) FROM bots WHERE visitor = ?2) < ?6
         AND (SELECT count(*) FROM bots WHERE network = ?3 AND day = ?4) < ?7`,
    )
    .bind(bot.id, bot.visitor, bot.network, bot.day, bot.model, BOTS_PER_VISITOR, BOTS_PER_NETWORK)
    .run();
  return meta.changes === 1;
}

/** Give a bot back, when it wasn't the visitor's fault that it couldn't be written. */
export async function returnBot(db: D1Database, id: string): Promise<void> {
  await db.prepare("DELETE FROM bots WHERE id = ?1").bind(id).run();
}

/** Use up one fix. Returns the bot's model, or null if this visitor has no such bot or no fixes left. */
export async function claimFix(db: D1Database, id: string, visitor: string): Promise<string | null> {
  const row = await db
    .prepare(
      `UPDATE bots SET requests = requests + 1
       WHERE id = ?1 AND visitor = ?2 AND requests < ?3 RETURNING model`,
    )
    .bind(id, visitor, REQUESTS_PER_BOT)
    .first<{ model: string }>();
  return row?.model ?? null;
}

/** Use up one improvement. Null if this visitor has no such bot or no improvements left. */
export async function claimImprovement(
  db: D1Database,
  id: string,
  visitor: string,
): Promise<{ model: string; left: number } | null> {
  const row = await db
    .prepare(
      `UPDATE bots SET improvements = improvements + 1, repairs = 0
       WHERE id = ?1 AND visitor = ?2 AND improvements < ?3 RETURNING model, improvements`,
    )
    .bind(id, visitor, IMPROVEMENTS_PER_BOT)
    .first<{ model: string; improvements: number }>();
  return row && { model: row.model, left: IMPROVEMENTS_PER_BOT - row.improvements };
}

/** Give an improvement back, when it wasn't the visitor's fault that it couldn't be written. */
export async function returnImprovement(db: D1Database, id: string): Promise<void> {
  // No repairs either: there is no new version to repair.
  await db
    .prepare("UPDATE bots SET improvements = improvements - 1, repairs = ?2 WHERE id = ?1")
    .bind(id, REPAIRS_PER_IMPROVEMENT)
    .run();
}

/** Use up the second attempt at the latest improvement. */
export async function claimRepair(
  db: D1Database,
  id: string,
  visitor: string,
): Promise<{ model: string; left: number } | null> {
  const row = await db
    .prepare(
      `UPDATE bots SET repairs = repairs + 1
       WHERE id = ?1 AND visitor = ?2 AND improvements > 0 AND repairs < ?3
       RETURNING model, improvements`,
    )
    .bind(id, visitor, REPAIRS_PER_IMPROVEMENT)
    .first<{ model: string; improvements: number }>();
  return row && { model: row.model, left: IMPROVEMENTS_PER_BOT - row.improvements };
}

/** Set money aside for one request. Returns its number, or null if today's budget is used up or
 *  new bots are paused. */
export async function reserve(
  db: D1Database,
  bot: string,
  day: string,
  limit: number,
): Promise<number | null> {
  const row = await db
    .prepare(
      `INSERT INTO requests (bot, day, dollars)
       SELECT ?1, ?2, ?3
       WHERE (SELECT coalesce(sum(dollars), 0) FROM requests WHERE day = ?2) + ?3 <= ?4
         AND NOT EXISTS (SELECT 1 FROM pause)
       RETURNING id`,
    )
    .bind(bot, day, RESERVED, limit)
    .first<{ id: number }>();
  return row?.id ?? null;
}

/** Replace the money set aside by the real price. If this never happens, the full amount counts. */
export async function settle(db: D1Database, request: number, dollars: number): Promise<void> {
  await db
    .prepare("UPDATE requests SET dollars = ?2, settled = 1 WHERE id = ?1")
    .bind(request, dollars)
    .run();
}
