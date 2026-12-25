import type { Bot, Standing } from "./types.ts";

export type State = "first" | "kept" | "rejected";
/** x and y run from 0 to 100, from the top left. */
export type Node = { version: number; state: State; x: number; y: number; rating: number | null };
export type Branch = { version: number; state: State; path: string };

/** Where the strongest and the weakest kept version sit. Below that is room for rejected ones. */
const TOP = 14;
const LOW = 58;

/** The ratings of a bot's versions. Only versions that were kept have one. */
export function ratingsOf(bot: string, table: Standing[]): Map<number, number> {
  return new Map(table.filter((row) => row.bot === bot).map((row) => [row.version, row.score]));
}

/** A bot's family tree. Versions go from left to right. The kept ones form the trunk, and the
 *  higher, the better their rating. The rejected ones hang below the version they came from, and
 *  the deeper, the more clearly they lost to it. `range` is the same for all trees, so that they
 *  can be compared. */
export function familyTree(
  bot: Bot,
  ratings: Map<number, number>,
  range: readonly [number, number],
): { nodes: Node[]; branches: Branch[] } {
  const nodes = new Map<number, Node>();
  const branches: Branch[] = [];
  const step = 100 / Math.max(1, bot.versions.length - 1);
  bot.versions.forEach((version, i) => {
    const x = i * step;
    const parent = version.parent === null ? undefined : nodes.get(version.parent);
    const verdict = version.verdict;
    const state: State = !parent ? "first" : verdict?.accepted === false ? "rejected" : "kept";
    const rating = ratings.get(version.version) ?? null;
    let y = parent?.y ?? LOW;
    if (state === "rejected" && verdict) {
      const share = verdict.wins / Math.max(1, verdict.wins + verdict.losses);
      y += 13 + 27 * (1 - Math.min(1, share / 0.6));
    } else if (rating !== null) {
      y = LOW - ((LOW - TOP) * (rating - range[0])) / Math.max(1e-9, range[1] - range[0]);
    }
    nodes.set(version.version, { version: version.version, state, x, y, rating });
    if (!parent) return;
    const [bend, middle] = [x - step * 0.7, x - step * 0.35];
    const path = `M${parent.x} ${parent.y}H${bend}C${middle} ${parent.y} ${middle} ${y} ${x} ${y}`;
    branches.push({ version: version.version, state, path });
  });
  return { nodes: [...nodes.values()], branches };
}

/** How many matches a version won against the bots written by hand, which never change. */
export function againstHumans(row: Standing, table: Standing[]): { won: number; played: number } {
  let won = 0;
  let played = 0;
  row.against.forEach((record, i) => {
    if (!record || table[i].author !== "human") return;
    won += record[0];
    played += record[0] + record[1] + record[2];
  });
  return { won, played };
}
