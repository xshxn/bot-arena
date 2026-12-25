import type { Match } from "./match.ts";
import type { Replay } from "./types.ts";

/** One unit's way through a match. */
export type Path = {
  id: number;
  owner: 0 | 1;
  number: number; // 1, 2, 3... within its team
  born: number; // the first turn it is on the board
  x: number[]; // by turn, starting at `born`; units never disappear
  y: number[];
  painted: number[]; // how many cells it had painted so far, by turn
};

export function unitPath(replay: Replay, id: number): Path | null {
  let path: Path | null = null;
  const team = new Set<number>();
  replay.frames.forEach((frame, turn) => {
    for (let i = 0; i < frame.u.length; i += 4) {
      const [unit, owner, x, y] = frame.u.slice(i, i + 4);
      if (!path) {
        if (unit !== id) continue;
        path = { id, owner: owner as 0 | 1, number: 0, born: turn, x: [], y: [], painted: [] };
      }
      if (unit !== id) continue;
      const before = path.painted.at(-1) ?? 0;
      const paints = turn > 0 && frame.p.includes((x + y * replay.width) * 2 + owner);
      path.x.push(x);
      path.y.push(y);
      path.painted.push(before + (paints ? 1 : 0));
    }
  });
  if (!path) return null;
  const found: Path = path;
  const last = replay.frames.at(-1)?.u ?? [];
  for (let i = 0; i < last.length; i += 4) {
    if (last[i + 1] === found.owner && last[i] <= id) team.add(last[i]);
  }
  found.number = team.size;
  return found;
}

/** Where a unit is at a moment between two turns, in cells. */
export function positionAt(path: Path, time: number): [number, number] {
  const at = Math.max(0, Math.min(path.x.length - 1, time - path.born));
  const turn = Math.floor(at);
  const next = Math.min(turn + 1, path.x.length - 1);
  const part = at - turn;
  return [
    path.x[turn] + (path.x[next] - path.x[turn]) * part,
    path.y[turn] + (path.y[next] - path.y[turn]) * part,
  ];
}

/** The unit closest to a point on the board, if it is near enough to be meant. In cells. */
export function unitNear(replay: Replay, turn: number, x: number, y: number, reach = 1.4): number | null {
  const units = replay.frames[turn].u;
  let best = reach;
  let found: number | null = null;
  for (let i = 0; i < units.length; i += 4) {
    const away = Math.hypot(units[i + 2] + 0.5 - x, units[i + 3] + 0.5 - y);
    if (away < best) [best, found] = [away, units[i]];
  }
  return found;
}

export function unitCount(replay: Replay, turn: number, owner: 0 | 1): number {
  const units = replay.frames[turn].u;
  let count = 0;
  for (let i = 1; i < units.length; i += 4) if (units[i] === owner) count++;
  return count;
}

export type Moment = { turn: number; text: string };

const SWING_TURNS = 20;

/** The turns worth jumping to, in order. `names` are the two players' names. */
export function moments(match: Match, names: readonly [string, string]): Moment[] {
  const { replay, scores, turns } = match;
  const found: Moment[] = [];

  const most = Math.max(unitCount(replay, turns, 0), unitCount(replay, turns, 1));
  for (let turn = 1; turn <= turns; turn++) {
    const full = ([0, 1] as const).filter((who) => unitCount(replay, turn, who) === most);
    if (full.length === 0) continue;
    const who = full.length === 2 ? "Both have" : `${names[full[0]]} is first to`;
    if (most > unitCount(replay, 0, 0)) found.push({ turn, text: `${who} ${most} units` });
    break;
  }

  const lead = scores.map(([a, b]) => a - b);
  let swing = 0;
  let from = 0;
  for (let turn = 0; turn + SWING_TURNS <= turns; turn++) {
    const change = lead[turn + SWING_TURNS] - lead[turn];
    if (Math.abs(change) > Math.abs(swing)) [swing, from] = [change, turn];
  }
  if (Math.abs(swing) >= 40) {
    const who = names[swing > 0 ? 0 : 1];
    found.push({ turn: from, text: `${who} gains ${Math.abs(swing)} cells in ${SWING_TURNS} turns` });
  }

  if (replay.draw) return found.sort((a, b) => a.turn - b.turn); // the rest is about the winner
  const { turn: low, behind } = match.lowPoint;
  if (behind >= 20) found.push({ turn: low, text: `${names[replay.winner]} is ${behind} cells behind` });
  const back = match.turnaround;
  if (back > 1) found.push({ turn: back, text: `${names[replay.winner]} takes the lead for good` });

  return found.sort((a, b) => a.turn - b.turn);
}
