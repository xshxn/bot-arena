/** What happens to a visitor's bot when a model has rewritten it. */
import type { MyBot } from "./builder.ts";

export type NewVersion = { number: number; hypothesis: string; change: string; code: string };
export type Tally = { won: number; lost: number; drawn: number }; // from the new version's side

const LONGEST_NOTE = 500;
const CLEAR = 10; // more wins than losses, out of 20: rare between two equal bots

type Draft = { strategy: string; hypothesis: string; change: string; code: string };

/** Versions that were turned down count as well, so the notes can't mix them up. */
export function nextVersion(bot: MyBot, draft: Draft): NewVersion {
  const short = (text: string) => text.replace(/\s+/g, " ").trim().slice(0, LONGEST_NOTE);
  return {
    number: (bot.notes?.length ?? 0) + 2,
    hypothesis: short(draft.hypothesis || (draft.change ? "" : draft.strategy)),
    change: short(draft.change),
    code: draft.code,
  };
}

export function tallyOf(games: ("new" | "old" | null)[]): Tally {
  const count = (winner: "new" | "old" | null) => games.filter((game) => game === winner).length;
  return { won: count("new"), lost: count("old"), drawn: count(null) };
}

/** The bot after the visitor's choice. Either way it remembers the idea and how it went, because
 *  the model gets these notes the next time. */
export function settleVersion(bot: MyBot, version: NewVersion, { won, lost, drawn }: Tally, kept: boolean): MyBot {
  const note = [
    `- v${version.number}, a change to v${bot.version ?? 1}.`,
    version.hypothesis && `Hypothesis: ${version.hypothesis}`,
    version.change && `Change: ${version.change}`,
    `Result: it won ${won}, lost ${lost} and drew ${drawn} matches against v${bot.version ?? 1}.`,
    kept ? "It was kept." : "It was rejected and is no longer in use.",
  ];
  const notes = [...(bot.notes ?? []), note.filter(Boolean).join(" ")];
  if (!kept) return { ...bot, notes };
  return { ...bot, notes, code: version.code, version: version.number, change: version.change || version.hypothesis, works: true };
}

/** Twenty matches show a big difference, but not a small one. */
export function judgeSeries({ won, lost }: Tally): string {
  if (won - lost >= CLEAR) return "The new version is clearly better at beating the old one.";
  if (lost - won >= CLEAR) return "The new version is clearly worse than the old one.";
  if (won === lost) return "There is no difference between them in these matches.";
  return `The ${won > lost ? "new" : "old"} version did better, but a result this close can also be luck.`;
}
