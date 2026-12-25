/** Plays matches in the browser. The work happens in public/arena/worker.js, in its own thread. */
import type { Frame } from "./types.ts";

const HANGS_AFTER = 6_000; // milliseconds without a sign of life

export type Played = {
  winner: 0 | 1 | null;
  scores: [number, number];
  forfeits: number[];
  errors: [number, number];
  last_error: [string | null, string | null];
  report: string | null; // why the loser lost, in words for a model
  replay: { width: number; height: number; frames: Frame[] };
};
export type Read =
  | { strategy: string; hypothesis: string; change: string; code: string; problem?: undefined }
  | { problem: string; code?: undefined };
export type Trial = { problem: string | null; wins: number };

type Beat = (player: number, turn: number) => void;
type Task =
  | { type: "read"; reply: string; truncated: boolean }
  | { type: "trial"; code: string; example: string }
  | { type: "play"; first: string; second: string; seed: number; explain: boolean };

/** A bot thought for so long that its thread had to be stopped. */
export class Stuck extends Error {
  readonly player: number | null; // null if it hung before the first turn
  constructor(player: number | null) {
    super("a bot got stuck");
    this.player = player;
  }
}

let running: Promise<Worker> | null = null;
let line: Promise<unknown> = Promise.resolve();

/** Load Python. It takes a few seconds the first time, so it's worth starting early. */
export function warmUp(): Promise<Worker> {
  running ??= new Promise<Worker>((resolve, reject) => {
    const worker = new Worker("/arena/worker.js", { type: "module" });
    const fail = (why: string) => {
      worker.terminate();
      running = null; // so it can be tried again
      reject(new Error(why));
    };
    worker.onerror = (event) => fail(event.message || "the worker couldn't start");
    worker.onmessage = ({ data }) => (data.type === "ready" ? resolve(worker) : fail(data.error));
  });
  running.catch(() => {});
  return running;
}

async function run<T>(task: Task, onBeat: Beat): Promise<T> {
  const worker = await warmUp();
  return new Promise<T>((resolve, reject) => {
    let player: number | null = null;
    let timer = 0;
    const stop = (error: Error) => {
      worker.terminate();
      running = null;
      reject(error);
    };
    const wait = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => stop(new Stuck(player)), HANGS_AFTER);
    };
    worker.onerror = (event) => {
      window.clearTimeout(timer);
      stop(new Error(event.message || "the worker crashed"));
    };
    worker.onmessage = ({ data }) => {
      if (data.type === "beat") {
        player = data.player;
        wait();
        onBeat(data.player, data.turn);
        return;
      }
      window.clearTimeout(timer);
      if (data.type === "done") resolve(data.result);
      else reject(new Error(data.error));
    };
    wait();
    worker.postMessage(task);
  });
}

/** One task after the other: there is only one thread, and phones have little memory. */
function inLine<T>(task: Task, onBeat: Beat = () => {}): Promise<T> {
  const result = line.then(() => run<T>(task, onBeat));
  line = result.catch(() => {});
  return result;
}

export const readBot = (reply: string, truncated: boolean) => inLine<Read>({ type: "read", reply, truncated });

export async function tryOut(code: string, example: string, onBeat: Beat): Promise<Trial> {
  try {
    return await inLine<Trial>({ type: "trial", code, example }, onBeat);
  } catch (error) {
    if (!(error instanceof Stuck)) throw error;
    const problem = "In a test match, your bot got stuck: one turn took several seconds. Look for a loop that never ends.";
    return { problem, wins: 0 };
  }
}

export const play = (first: string, second: string, seed: number, onBeat?: Beat, explain = false) =>
  inLine<Played>({ type: "play", first, second, seed, explain }, onBeat);

/** Two versions of a bot play each other, on every map from both sides. */
export async function compare(
  before: string,
  after: string,
  games: number,
  onGame: (winner: "new" | "old" | null, played: number) => void,
): Promise<void> {
  const first = crypto.getRandomValues(new Uint32Array(1))[0] >> 2;
  for (let game = 0; game < games; game++) {
    const side = game % 2; // where the new version plays
    const codes = side === 0 ? [after, before] : [before, after];
    let winner: number | null;
    try {
      winner = (await play(codes[0], codes[1], first + (game >> 1))).winner;
    } catch (error) {
      // Getting stuck loses the match, as it would in the arena.
      if (!(error instanceof Stuck) || error.player === null) throw error;
      winner = 1 - error.player;
    }
    onGame(winner === null ? null : winner === side ? "new" : "old", game + 1);
  }
}
