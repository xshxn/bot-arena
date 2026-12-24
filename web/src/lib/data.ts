/** Reads the exported data while the site is being built. Only for server components. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { Bot, ReplayInfo, Site, Standing } from "./types";

function read<T>(name: string): T {
  return JSON.parse(readFileSync(join(process.cwd(), "public", "data", name), "utf8"));
}

export const getSite = () => read<Site>("site.json");
export const getLeaderboard = () => read<Standing[]>("leaderboard.json");
export const getBots = () => read<Bot[]>("bots.json");
export const getReplays = () => read<ReplayInfo[]>("replays.json");
