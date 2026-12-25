/** Reads the exported data while the site is being built. Only for server components. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { againstHumans, ratingsOf } from "./family";
import type { Bot, Experiments, Opponent, ReplayInfo, Site, Standing } from "./types";

function read<T>(name: string): T {
  return JSON.parse(readFileSync(join(process.cwd(), "public", "data", name), "utf8"));
}

export const getSite = () => read<Site>("site.json");
export const getLeaderboard = () => read<Standing[]>("leaderboard.json");
export const getBots = () => read<Bot[]>("bots.json");
export const getExperiments = () => read<Experiments>("experiments.json");
export const getReplays = () => read<ReplayInfo[]>("replays.json");

/** Who visitors can play against. The code is left out: the page only loads it for a match. */
export function getOpponents(): Opponent[] {
  const bots = read<(Opponent & { code: string })[]>("../arena/bots.json");
  return bots.map(({ bot, version, author, about }) => ({ bot, version, author, about }));
}

/** Every bot that evolved, with the ratings of its versions, on one scale for all of them. */
export function getFamilies() {
  const table = getLeaderboard();
  const families = getBots().map((bot) => {
    const ratings = [...ratingsOf(bot.bot, table)];
    const kept = bot.versions.filter((version) => version.verdict?.accepted).length;
    const row = (version: number) => table.find((r) => r.bot === bot.bot && r.version === version);
    const [first, last] = [row(bot.versions[0].version), row(bot.current)];
    let change = `${kept} of ${bot.versions.length - 1} rewrites were kept.`;
    if (first && last) {
      // The rating also rises when a bot gets better at beating its own relatives. These don't change.
      const [before, after] = [againstHumans(first, table), againstHumans(last, table)];
      change += ` Matches won against hand-written bots: ${before.won} of ${before.played} at first, ${after.won} now.`;
    }
    return { bot, ratings, change };
  });
  const all = families.flatMap((family) => family.ratings.map(([, rating]) => rating));
  const range: [number, number] = [Math.min(...all), Math.max(...all)];
  return { families, range };
}
