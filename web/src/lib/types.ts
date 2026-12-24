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
};

export type Verdict = {
  accepted: boolean;
  reason: string;
  wins: number;
  losses: number;
  draws: number;
  better: number;
  worse: number;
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
  kind: "comeback" | "closest" | "upset" | "evolution";
  reason: string;
  players: [Player, Player];
  scores: [number, number];
  winner: 0 | 1;
};

/** u: id, owner, x, y for each unit. p: painted cells as cell * 2 + owner. e: energy cells.
 *  n: energy each player holds. A cell is x + y * width. */
export type Frame = { u: number[]; p: number[]; e: number[]; n: [number, number] };

export type Replay = ReplayInfo & { width: number; height: number; frames: Frame[] };
