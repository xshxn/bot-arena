"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { moments, type Path, positionAt, unitCount, unitNear, unitPath } from "@/lib/follow";
import { fitCanvas, loadMatch, type Match, prefersCalm, TEAM } from "@/lib/match";
import { playerName } from "@/lib/names";
import type { ReplayInfo } from "@/lib/types";

const SPEEDS = [0.5, 1, 2, 4];
const TURNS_PER_SECOND = 12; // at normal speed, so a match takes 25 seconds
const TRAIL = 50; // turns
const ZOOM = 2.1; // while following a unit

/** Everything the animation changes many times a second. It lives outside of React's state, because
 *  React would otherwise rebuild the whole page for every frame. */
type Live = { time: number; x: number; y: number; zoom: number; stale: boolean };

type Props = {
  info: ReplayInfo;
  next?: ReplayInfo;
  live?: { match: Match; names: [string, string] }; // played just now, so there is nothing to load
  children?: React.ReactNode; // more buttons
  notice?: React.ReactNode; // right under the controls, where it can't be missed
};

export function Viewer({ info, next, live: played, children, notice }: Props) {
  const [match, setMatch] = useState<Match | null>(null);
  const [failed, setFailed] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [ended, setEnded] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [path, setPath] = useState<Path | null>(null);
  const [shared, setShared] = useState<string | null>(null);
  const live = useRef<Live>({ time: 0, x: 0.5, y: 0.5, zoom: 1, stale: true });
  const root = useRef<HTMLDivElement>(null);
  const boardRef = useRef<HTMLCanvasElement>(null);
  const chartRef = useRef<HTMLCanvasElement>(null);
  const slider = useRef<HTMLInputElement>(null);
  const hover = useRef<HTMLOutputElement>(null);

  const names = useMemo(
    () => played?.names ?? (info.players.map(playerName) as [string, string]),
    [info, played],
  );
  const story = useMemo(() => (match ? moments(match, names) : []), [match, names]);

  useEffect(() => {
    if (played) {
      setPlaying(!prefersCalm());
      setMatch(played.match);
      return;
    }
    let gone = false;
    loadMatch(info.id).then(
      (loaded) => {
        if (gone) return;
        // A shared link opens at its moment and waits there. Otherwise the match just starts.
        const wanted = new URLSearchParams(window.location.search).get("t");
        const turn = wanted === null ? Number.NaN : Number(wanted);
        if (Number.isFinite(turn)) live.current.time = Math.max(0, Math.min(loaded.turns, Math.floor(turn)));
        else setPlaying(!prefersCalm());
        setMatch(loaded);
      },
      () => !gone && setFailed(true),
    );
    return () => {
      gone = true;
    };
  }, [info.id, played]);

  useEffect(() => {
    const board = boardRef.current;
    const chart = chartRef.current;
    const box = root.current;
    const ctx = board?.getContext("2d");
    const lines = chart?.getContext("2d");
    if (!match || !board || !chart || !box || !ctx || !lines) return;
    const state = live.current;
    const calm = prefersCalm();
    const field = (name: string) => box.querySelector(`[data-live="${name}"]`);
    const spots = {
      turn: field("turn"),
      painted: field("painted"),
      score: [field("score0"), field("score1")],
      units: [field("units0"), field("units1")],
    };
    state.stale = true;
    let frame = 0;
    let last = performance.now();
    let lastTurn = -1;

    const write = (turn: number) => {
      const score = match.scores[turn];
      box.style.setProperty("--share", String(score[0] / (score[0] + score[1])));
      if (spots.turn) spots.turn.textContent = String(turn);
      for (const who of [0, 1] as const) {
        const units = unitCount(match.replay, turn, who);
        const energy = match.replay.frames[turn].n[who];
        const [scoreSpot, unitsSpot] = [spots.score[who], spots.units[who]];
        if (scoreSpot) scoreSpot.textContent = String(score[who]);
        if (unitsSpot) unitsSpot.textContent = `${units} units, ${energy} energy`;
      }
      if (path && spots.painted) {
        const alive = turn - path.born;
        spots.painted.textContent = alive < 0 ? "not built yet" : `${path.painted[alive]} cells painted so far`;
      }
      const lead = score[0] - score[1];
      const ahead = lead === 0 ? "level" : `${names[lead > 0 ? 0 : 1]} ahead by ${Math.abs(lead)}`;
      slider.current?.setAttribute("aria-valuetext", `Turn ${turn}, ${ahead}`);
    };

    const drawChart = () => {
      const { width, height } = fitCanvas(chart);
      const middle = height / 2;
      const most = Math.max(60, ...match.scores.map(([a, b]) => Math.abs(a - b)));
      lines.clearRect(0, 0, width, height);
      for (let x = 0; x < width; x += 3) {
        const turn = Math.round((x / width) * match.turns);
        const [a, b] = match.scores[turn];
        const lead = ((a - b) / most) * (middle - 4);
        lines.globalAlpha = turn <= state.time ? 1 : 0.28;
        lines.fillStyle = TEAM[lead >= 0 ? 0 : 1];
        lines.fillRect(x, lead >= 0 ? middle - lead : middle, 2, Math.max(1, Math.abs(lead)));
      }
      lines.globalAlpha = 1;
      lines.fillStyle = "#fff";
      lines.fillRect((state.time / match.turns) * width - 1, 0, 2, height);
    };

    const drawTrail = (size: number) => {
      if (!path || state.time < path.born) return;
      const cell = size / match.replay.width;
      const now = Math.floor(state.time);
      ctx.globalAlpha = 1;
      ctx.lineCap = "round";
      ctx.strokeStyle = "#fff";
      const start = Math.max(path.born, now - TRAIL);
      for (let turn = start; turn <= now; turn++) {
        const [x0, y0] = positionAt(path, turn);
        const [x1, y1] = positionAt(path, Math.min(turn + 1, state.time));
        ctx.lineWidth = cell * 0.24 * (1 - (state.time - turn) / (TRAIL + 1)); // thinner with age
        ctx.beginPath();
        ctx.moveTo((x0 + 0.5) * cell, (y0 + 0.5) * cell);
        ctx.lineTo((x1 + 0.5) * cell, (y1 + 0.5) * cell);
        ctx.stroke();
      }
      const [x, y] = positionAt(path, state.time);
      ctx.lineWidth = cell * 0.12;
      ctx.beginPath();
      ctx.arc((x + 0.5) * cell, (y + 0.5) * cell, cell * 0.95, 0, 7);
      ctx.stroke();
    };

    const loop = (now: number) => {
      const passed = Math.min(0.1, (now - last) / 1000);
      last = now;
      frame = requestAnimationFrame(loop);
      if (playing) {
        state.time += passed * TURNS_PER_SECOND * speed;
        state.stale = true;
        if (state.time >= match.turns) {
          state.time = match.turns;
          setPlaying(false);
          setEnded(true);
        }
      }

      // The camera glides to where it should be. It never shows anything outside the board.
      const zoom = path ? ZOOM : 1;
      const edge = 0.5 / zoom;
      const inside = (value: number) => Math.max(edge, Math.min(1 - edge, value));
      const [unitX, unitY] = path ? positionAt(path, state.time) : [0, 0];
      const toX = path ? inside((unitX + 0.5) / match.replay.width) : 0.5;
      const toY = path ? inside((unitY + 0.5) / match.replay.height) : 0.5;
      const away = Math.abs(toX - state.x) + Math.abs(toY - state.y) + Math.abs(zoom - state.zoom);
      if (away > 0) {
        const step = calm || away < 0.0005 ? 1 : 1 - Math.exp(-passed * 6);
        state.x += (toX - state.x) * step;
        state.y += (toY - state.y) * step;
        state.zoom += (zoom - state.zoom) * step;
        state.stale = true;
      }
      if (!state.stale) return;
      state.stale = false;

      const { width: size } = fitCanvas(board);
      ctx.clearRect(0, 0, size, size);
      ctx.save();
      ctx.translate(size / 2, size / 2);
      ctx.scale(state.zoom, state.zoom);
      ctx.translate(-state.x * size, -state.y * size);
      match.draw(ctx, size, state.time, () => drawTrail(size));
      ctx.restore();
      drawChart();
      if (slider.current) slider.current.value = String(state.time);
      const turn = Math.floor(state.time);
      if (turn !== lastTurn) write(turn);
      lastTurn = turn;
    };
    frame = requestAnimationFrame(loop);
    const redraw = new ResizeObserver(() => {
      state.stale = true;
    });
    redraw.observe(board);
    redraw.observe(chart);
    return () => {
      cancelAnimationFrame(frame);
      redraw.disconnect();
    };
  }, [match, playing, speed, path, names]);

  const seek = (time: number) => {
    if (!match) return;
    live.current.time = Math.max(0, Math.min(match.turns, time));
    live.current.stale = true;
    setEnded(live.current.time >= match.turns);
    setShared(null);
  };

  const toggle = () => {
    if (!match) return;
    if (!playing && live.current.time >= match.turns) seek(0);
    setPlaying(!playing);
  };

  const step = (turns: number) => {
    setPlaying(false);
    seek(Math.floor(live.current.time) + turns);
  };

  /** The next unit on the board, blue ones first; after the last one, none. */
  const followNext = () => {
    if (!match) return;
    const units = match.replay.frames[Math.floor(live.current.time)].u;
    const ids: number[] = [];
    for (const who of [0, 1]) for (let i = 0; i < units.length; i += 4) if (units[i + 1] === who) ids.push(units[i]);
    const id = ids[path ? ids.indexOf(path.id) + 1 : 0];
    setPath(id === undefined ? null : unitPath(match.replay, id));
  };

  /** From a pointer position to the unit there, also when the camera is zoomed in. */
  const unitAt = (event: React.PointerEvent | React.MouseEvent) => {
    const board = boardRef.current;
    if (!match || !board) return null;
    const area = board.getBoundingClientRect();
    const { x, y, zoom, time } = live.current;
    const boardX = ((event.clientX - area.left) / area.width - 0.5) / zoom + x;
    const boardY = ((event.clientY - area.top) / area.height - 0.5) / zoom + y;
    const { width, height } = match.replay;
    return unitNear(match.replay, Math.floor(time), boardX * width, boardY * height);
  };

  const share = async () => {
    setPlaying(false);
    const turn = Math.floor(live.current.time);
    const link = `${window.location.origin}${window.location.pathname}?t=${turn}`;
    window.history.replaceState(null, "", link);
    try {
      await navigator.clipboard.writeText(link);
      setShared(`Link to turn ${turn} copied`);
    } catch {
      setShared("Copy the link from the address bar");
    }
  };

  const peek = (event: React.PointerEvent<HTMLInputElement>) => {
    const label = hover.current;
    if (!match || !label) return;
    const area = event.currentTarget.getBoundingClientRect();
    const part = Math.max(0, Math.min(1, (event.clientX - area.left) / area.width));
    const turn = Math.round(part * match.turns);
    const [a, b] = match.scores[turn];
    label.textContent = `Turn ${turn}: ${a === b ? "level" : `${names[a > b ? 0 : 1]} +${Math.abs(a - b)}`}`;
    label.style.left = `${part * 100}%`;
    label.style.transform = `translateX(${part * -100}%)`;
  };

  const actions = useRef({ toggle, step, seek, followNext, stopFollowing: () => setPath(null) });
  actions.current = { toggle, step, seek, followNext, stopFollowing: () => setPath(null) };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target as HTMLElement;
      if (event.key === " " && target.closest("button, a, summary")) return; // it already means "press this"
      if (target.closest("textarea, select, input:not([type=range])")) return; // somebody is typing
      const { toggle, step, seek, followNext, stopFollowing } = actions.current;
      const far = event.shiftKey ? 10 : 1;
      const keys: Record<string, () => void> = {
        " ": toggle,
        ArrowLeft: () => step(-far),
        ArrowRight: () => step(far),
        Home: () => seek(0),
        End: () => seek(Number.POSITIVE_INFINITY),
        f: followNext,
        Escape: stopFollowing,
      };
      const action = keys[event.key];
      if (!action) return;
      event.preventDefault();
      action();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const label = !playing && ended ? "Play again" : playing ? "Pause" : "Play";
  return (
    <div className="viewer" ref={root} data-ended={ended}>
      <div className="tug">
        {([0, 1] as const).map((who) => (
          <div key={who}>
            <h2>
              {names[who]}
              {ended && !info.draw && info.winner === who && <em> wins</em>}
            </h2>
            <p>
              <b data-live={`score${who}`}>3</b>
              <span data-live={`units${who}`}>3 units, 0 energy</span>
            </p>
          </div>
        ))}
      </div>

      <div className="viewer-board">
        <canvas
          ref={boardRef}
          role="img"
          aria-label={`The board: ${names[0]} in blue against ${names[1]} in orange`}
          onClick={(event) => {
            const id = unitAt(event);
            setPath(match && id !== null && id !== path?.id ? unitPath(match.replay, id) : null);
          }}
          onPointerMove={(event) => {
            event.currentTarget.style.cursor = unitAt(event) === null ? "default" : "pointer";
          }}
        />
        {!match && <p className="viewer-note">{failed ? "This match couldn't be loaded. Reload the page to try again." : "Loading the match"}</p>}
      </div>

      <div className="viewer-side">
        <div className="timeline">
          <canvas ref={chartRef} aria-hidden="true" />
          <input
            ref={slider}
            type="range"
            min={0}
            max={match?.turns ?? 300}
            step="any"
            defaultValue={0}
            disabled={!match}
            aria-label="Moment in the match"
            onInput={(event) => seek(Number(event.currentTarget.value))}
            onPointerMove={peek}
          />
          <output ref={hover} aria-hidden="true" />
        </div>

        <div className="controls">
          <button type="button" className="play" onClick={toggle} disabled={!match} aria-label={label} title={label}>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              {playing ? (
                <path d="M5 3h5v18H5zM14 3h5v18h-5z" />
              ) : ended ? (
                <path d="M12 4V0L6 6l6 6V7a6 6 0 1 1-6 6H3a9 9 0 1 0 9-9z" />
              ) : (
                <path d="M5 2l17 10L5 22z" />
              )}
            </svg>
          </button>
          <p className="turn">
            turn <b data-live="turn">0</b>
          </p>
          <div className="speeds" role="group" aria-label="Speed">
            {SPEEDS.map((value) => (
              <button key={value} type="button" aria-pressed={speed === value} onClick={() => setSpeed(value)}>
                {value === 0.5 ? "½" : value}×
              </button>
            ))}
          </div>
        </div>

        {notice}

        {story.length > 0 && (
          <ol className="moments" aria-label="Key moments">
            {story.map((moment) => (
              <li key={moment.text}>
                <button type="button" onClick={() => seek(moment.turn)}>
                  <span>{moment.turn}</span>
                  {moment.text}
                </button>
              </li>
            ))}
          </ol>
        )}

        <div className="follow" data-on={path !== null} data-owner={path?.owner}>
          <p>
            {path ? (
              <>
                Following {names[path.owner]}&apos;s unit {path.number}, <span data-live="painted" />
              </>
            ) : (
              "Click a unit on the board to follow it."
            )}
          </p>
          <button type="button" onClick={followNext} disabled={!match}>
            {path ? "Next unit" : "Pick one for me"}
          </button>
          {path && (
            <button type="button" onClick={() => setPath(null)}>
              Stop
            </button>
          )}
        </div>

        <div className="viewer-links">
          {!played && (
            <button type="button" onClick={share} disabled={!match}>
              Share this moment
            </button>
          )}
          {next && <Link href={`/replays/${next.id}/`}>Next match</Link>}
          {children}
          <p role="status">{shared}</p>
        </div>
        <p className="keys">
          <kbd>Space</kbd> play <kbd>←</kbd> <kbd>→</kbd> one turn, ten with <kbd>Shift</kbd> <kbd>F</kbd> follow{" "}
          <kbd>Esc</kbd> stop following
        </p>
      </div>
    </div>
  );
}
