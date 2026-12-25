/** The files that scripts/export.py writes. */

export type Player = { bot: string; version: number; author: string };

export type Site = {
  matches: number;
  versions: number;
  rewrites: number;
  kept: number;
  requests: number;
  cost: number;
};

export type Standing = Player & {
  score: number;
  skill: number;
  uncertainty: number;
  wins: number;
  draws: number;
  losses: number;
  about: string; // only for bots written by hand
  /** [wins, draws, losses] against every bot in the table, in its order. null: they never met. */
  against: ([number, number, number] | null)[];
};

export type Verdict = {
  accepted: boolean;
  reason: string;
  wins: number;
  losses: number;
  draws: number;
  better: number;
  worse: number;
  needed: number; // wins it takes to rule out luck
};

export type BotVersion = {
  version: number;
  parent: number | null;
  strategy?: string;
  hypothesis?: string;
  change?: string;
  verdict: Verdict | null;
};

export type Bot = { bot: string; author: string; current: number; versions: BotVersion[] };

export type ReplayInfo = {
  id: number;
  kind: "comeback" | "closest" | "upset" | "evolution" | "live"; // live: just played by a visitor
  reason: string;
  players: [Player, Player];
  scores: [number, number];
  winner: 0 | 1;
  draw?: boolean; // only in live matches; `winner` means nothing then
};

/** One of the arena's bots that visitors can play against. */
export type Opponent = Player & { about: string };

/** u: id, owner, x, y for each unit. p: painted cells as cell * 2 + owner. e: energy cells.
 *  n: energy each player holds. A cell is x + y * width. */
export type Frame = { u: number[]; p: number[]; e: number[]; n: [number, number] };

export type Replay = ReplayInfo & { width: number; height: number; frames: Frame[] };

export const RUNS = {
  control: { letter: "A", title: "A: control", text: "The normal way. A new version has to beat the old one." },
  strict: { letter: "B", title: "B: stricter test", text: "It must also be clearly better against bots that never change." },
  "no-reports": { letter: "C", title: "C: no loss reports", text: "The models see only their results, not why they lost." },
} as const;

export type RunName = keyof typeof RUNS;

/** What one run did for one bot. The exam is played against bots it never met. */
export type RunResult = {
  bot: string;
  model: string;
  generations: ("kept" | "rejected" | "no losses" | "failed")[];
  games: number; // in the exam, for each version
  before: number; // exam games won by the first version
  after: number; // and by the last one
  chance: number; // that luck alone explains the difference
  cents: number; // what its rewrites cost
};

export type Experiments = Record<RunName, RunResult[]>;
