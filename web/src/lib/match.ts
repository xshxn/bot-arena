import type { Replay } from "./types.ts";

export const TEAM = ["#3d8bff", "#ff6b2c"] as const;
const HOT = ["#b9d6ff", "#ffd2b8"] as const;
const ENERGY = "#ffe27a";
const FRESH = 7; // turns a newly painted cell stays bright

/** A replay that can jump to any turn. The files only store what changed each turn, so the whole
 *  board is worked out once for every turn: 576 cells x 301 turns is only 170 KB. */
export class Match {
  readonly replay: Replay;
  readonly turns: number;
  readonly cells: number;
  readonly scores: [number, number][] = [];
  private readonly owner: Int8Array; // -1 empty, or the player
  private readonly since: Int16Array; // the turn it was painted

  constructor(replay: Replay) {
    this.replay = replay;
    this.cells = replay.width * replay.height;
    this.turns = replay.frames.length - 1;
    this.owner = new Int8Array(this.cells * replay.frames.length).fill(-1);
    this.since = new Int16Array(this.cells * replay.frames.length).fill(-99);
    replay.frames.forEach((frame, turn) => {
      const start = turn * this.cells;
      if (turn > 0) {
        this.owner.copyWithin(start, start - this.cells, start);
        this.since.copyWithin(start, start - this.cells, start);
      }
      for (const value of frame.p) {
        this.owner[start + (value >> 1)] = value & 1;
        this.since[start + (value >> 1)] = turn;
      }
      const score: [number, number] = [0, 0];
      for (let cell = 0; cell < this.cells; cell++) {
        const who = this.owner[start + cell];
        if (who >= 0) score[who]++;
      }
      this.scores.push(score);
    });
  }

  /** The turn at which the winner was furthest behind. */
  get lowPoint(): { turn: number; behind: number } {
    const { winner } = this.replay;
    let turn = 0;
    let behind = 0;
    this.scores.forEach((score, t) => {
      const gap = score[1 - winner] - score[winner];
      if (gap > behind) [turn, behind] = [t, gap];
    });
    return { turn, behind };
  }

  /** The first turn after the low point from which the winner stayed ahead. */
  get turnaround(): number {
    const { winner } = this.replay;
    for (let t = this.turns; t > 0; t--) {
      if (this.scores[t][winner] <= this.scores[t][1 - winner]) return Math.min(t + 1, this.turns);
    }
    return 0;
  }

  /** Draw the board at a moment. `time` can lie between two turns: units then glide.
   *  `beneath` can draw something on the ground, below the units. */
  draw(ctx: CanvasRenderingContext2D, size: number, time: number, beneath?: () => void): void {
    const { width, height, frames } = this.replay;
    const turn = Math.max(0, Math.min(this.turns, Math.floor(time)));
    const part = Math.max(0, Math.min(1, time - turn));
    const cell = size / width;
    const gap = Math.max(0.5, cell * 0.05);
    const start = turn * this.cells;

    ctx.clearRect(0, 0, size, (size * height) / width);
    for (let i = 0; i < this.cells; i++) {
      const x = (i % width) * cell;
      const y = Math.floor(i / width) * cell;
      const who = this.owner[start + i];
      if (who < 0) {
        ctx.globalAlpha = 1;
        ctx.fillStyle = "#12141b";
        ctx.fillRect(x + gap, y + gap, cell - 2 * gap, cell - 2 * gap);
        continue;
      }
      const age = time - this.since[start + i];
      ctx.globalAlpha = 0.62;
      ctx.fillStyle = TEAM[who];
      ctx.fillRect(x + gap, y + gap, cell - 2 * gap, cell - 2 * gap);
      if (age < FRESH) {
        ctx.globalAlpha = 0.75 * (1 - age / FRESH);
        ctx.fillStyle = HOT[who];
        ctx.fillRect(x + gap, y + gap, cell - 2 * gap, cell - 2 * gap);
      }
    }

    ctx.globalAlpha = 1;
    ctx.fillStyle = ENERGY;
    for (const at of frames[turn].e) {
      const pulse = 0.2 + 0.05 * Math.sin(time * 0.9 + at);
      ctx.beginPath();
      ctx.arc(((at % width) + 0.5) * cell, (Math.floor(at / width) + 0.5) * cell, cell * pulse, 0, 7);
      ctx.fill();
    }

    beneath?.();
    ctx.globalAlpha = 1;
    const next = new Map<number, [number, number]>();
    const after = frames[Math.min(turn + 1, this.turns)].u;
    for (let i = 0; i < after.length; i += 4) next.set(after[i], [after[i + 2], after[i + 3]]);
    const now = frames[turn].u;
    for (let i = 0; i < now.length; i += 4) {
      const [id, who, x, y] = [now[i], now[i + 1], now[i + 2], now[i + 3]];
      const [toX, toY] = next.get(id) ?? [x, y];
      const px = (x + (toX - x) * part) * cell;
      const py = (y + (toY - y) * part) * cell;
      ctx.fillStyle = TEAM[who];
      ctx.globalAlpha = 0.35;
      ctx.beginPath();
      ctx.arc(px + cell / 2, py + cell / 2, cell * 0.95, 0, 7);
      ctx.fill();
      ctx.globalAlpha = 1;
      ctx.fillStyle = "#fff";
      ctx.beginPath();
      ctx.roundRect(px + cell * 0.12, py + cell * 0.12, cell * 0.76, cell * 0.76, cell * 0.2);
      ctx.fill();
      ctx.fillStyle = TEAM[who];
      ctx.beginPath();
      ctx.roundRect(px + cell * 0.26, py + cell * 0.26, cell * 0.48, cell * 0.48, cell * 0.1);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }
}

const loaded = new Map<number, Promise<Match>>();

/** Every match is downloaded once, however many components show it. */
export function loadMatch(id: number): Promise<Match> {
  let match = loaded.get(id);
  if (!match) {
    match = fetch(`/data/replays/${id}.json`).then(async (answer) => {
      if (!answer.ok) throw new Error(`replay ${id}: HTTP ${answer.status}`);
      return new Match(await answer.json());
    });
    match.catch(() => loaded.delete(id)); // so it can be tried again
    loaded.set(id, match);
  }
  return match;
}

/** Make a canvas sharp on every screen. Returns its size in CSS pixels. */
export function fitCanvas(canvas: HTMLCanvasElement): { width: number; height: number } {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
  }
  canvas.getContext("2d")?.setTransform(ratio, 0, 0, ratio, 0, 0);
  return { width, height };
}

export const prefersCalm = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
