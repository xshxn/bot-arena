"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { fitCanvas, loadMatch, type Match, prefersCalm, TEAM } from "@/lib/match";
import { playerName } from "@/lib/names";
import type { ReplayInfo } from "@/lib/types";

type Scene = { from: number; title: string; text: string };

function scenes(match: Match): Scene[] {
  const { players, winner, scores } = match.replay;
  const hero = playerName(players[winner]);
  const rival = playerName(players[1 - winner]);
  const { turn, behind } = match.lowPoint;
  const back = match.turnaround;
  return [
    { from: 0, title: "Three units each", text: "Two programs, both written by an AI. Keep scrolling to play the match." },
    { from: 12, title: "Step on it, own it", text: "A unit paints every cell it enters, and can paint over the enemy's color." },
    {
      from: Math.round(turn * 0.45),
      title: "Energy buys units",
      text: "The yellow dots are energy. Three of them buy another unit, up to twelve.",
    },
    { from: turn - 12, title: `${behind} cells behind`, text: `Turn ${turn}. ${hero} looks finished, and ${rival} owns most of the board.` },
    { from: turn + Math.round((back - turn) * 0.35), title: "Then it turns", text: `${hero} takes the board back, cell by cell.` },
    { from: back, title: "In front", text: `Turn ${back}. ${hero} takes the lead and never gives it back.` },
    {
      from: match.turns - 4,
      title: `${hero} wins`,
      text: `${scores[winner]} cells to ${scores[1 - winner]}. No human wrote a line of either bot.`,
    },
  ];
}

/** A real match that plays while the visitor scrolls, forwards and backwards. */
export function ScrollMatch({ info }: { info: ReplayInfo }) {
  const section = useRef<HTMLElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const chartRef = useRef<HTMLCanvasElement>(null);
  const hud = useRef<HTMLDivElement>(null);
  const [match, setMatch] = useState<Match | null>(null);
  const [failed, setFailed] = useState(false);
  const [scene, setScene] = useState(0);

  useEffect(() => {
    let gone = false;
    loadMatch(info.id).then(
      (loaded) => !gone && setMatch(loaded),
      () => !gone && setFailed(true),
    );
    return () => {
      gone = true;
    };
  }, [info.id]);

  useEffect(() => {
    const box = section.current;
    const canvas = canvasRef.current;
    const chart = chartRef.current;
    if (!match || !box || !canvas || !chart) return;
    const ctx = canvas.getContext("2d");
    const lines = chart.getContext("2d");
    if (!ctx || !lines) return;
    const story = scenes(match);
    const calm = prefersCalm();
    let shown = -1; // where the animation is; it follows the scroll position smoothly
    let frame = 0;
    let visible = false;
    let tiltX = 0;
    let tiltY = 0;

    const drawChart = (time: number) => {
      const { width, height } = fitCanvas(chart);
      const middle = height / 2;
      lines.clearRect(0, 0, width, height);
      for (let x = 0; x < width; x += 3) {
        const turn = Math.round((x / width) * match.turns);
        const [a, b] = match.scores[turn];
        const lead = ((a - b) / match.cells) * height * 0.9;
        lines.globalAlpha = turn <= time ? 1 : 0.22;
        lines.fillStyle = TEAM[lead >= 0 ? 0 : 1];
        lines.fillRect(x, lead >= 0 ? middle - lead : middle, 2, Math.max(1, Math.abs(lead)));
      }
      lines.globalAlpha = 1;
      lines.fillStyle = "#fff";
      lines.fillRect((time / match.turns) * width - 1, 0, 2, height);
    };

    const loop = () => {
      const room = box.offsetHeight - window.innerHeight;
      const target = Math.max(0, Math.min(1, -box.getBoundingClientRect().top / room));
      const first = shown < 0;
      const before = shown;
      shown = first || calm ? target : shown + (target - shown) * 0.14;
      if (Math.abs(target - shown) < 0.0002) shown = target;
      frame = visible ? requestAnimationFrame(loop) : 0;
      // The match runs from 8% to 94% of the way; before and after, the board tilts.
      const time = Math.max(0, Math.min(1, (shown - 0.08) / 0.86)) * match.turns;
      const lying = calm ? 0 : Math.max(0, 1 - shown / 0.1);
      if (stage.current) {
        stage.current.style.transform =
          `rotateX(${lying * 56 + tiltX}deg) rotateZ(${lying * -32}deg) rotateY(${tiltY}deg) scale(${1 - lying * 0.18})`;
      }
      if (shown === before && !first) return;
      match.draw(ctx, fitCanvas(canvas).width, time);
      drawChart(time);
      const turn = Math.floor(time);
      const score = match.scores[turn];
      if (hud.current) {
        const [blue, now, orange] = hud.current.querySelectorAll("[data-value]");
        blue.textContent = String(score[0]);
        now.textContent = String(turn);
        orange.textContent = String(score[1]);
        hud.current.style.setProperty("--share", String(score[0] / (score[0] + score[1])));
      }
      let current = 0;
      story.forEach((part, i) => {
        if (turn >= part.from) current = i;
      });
      setScene(current);
    };

    const watcher = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible && !frame) frame = requestAnimationFrame(loop);
    });
    watcher.observe(box);
    const redraw = new ResizeObserver(() => {
      shown = -1;
    });
    redraw.observe(canvas);
    const lean = (event: PointerEvent) => {
      if (calm || event.pointerType !== "mouse") return;
      tiltY = (event.clientX / window.innerWidth - 0.5) * 10;
      tiltX = (0.5 - event.clientY / window.innerHeight) * 10;
    };
    box.addEventListener("pointermove", lean);
    return () => {
      cancelAnimationFrame(frame);
      watcher.disconnect();
      redraw.disconnect();
      box.removeEventListener("pointermove", lean);
    };
  }, [match]);

  const jump = (event: React.MouseEvent<HTMLCanvasElement>) => {
    const box = section.current;
    if (!box) return;
    const area = event.currentTarget.getBoundingClientRect();
    const part = (event.clientX - area.left) / area.width;
    const top = box.getBoundingClientRect().top + window.scrollY;
    window.scrollTo({ top: top + (box.offsetHeight - window.innerHeight) * (0.08 + part * 0.86), behavior: "smooth" });
  };

  const story = match ? scenes(match) : [];
  return (
    <section className="scroll-match" ref={section} aria-label="A real match, played by scrolling">
      <div className="scroll-stage">
        <div className="story" aria-live="off">
          {failed && <p>This match couldn&apos;t be loaded. Reload the page to try again.</p>}
          {story.map((part, i) => (
            <div key={part.title} className="scene" data-state={i === scene ? "on" : i < scene ? "past" : "next"}>
              <h2>{part.title}</h2>
              <p>{part.text}</p>
            </div>
          ))}
        </div>
        <div className="board-side">
          <div className="hud" ref={hud}>
            <span className="blue">
              {playerName(info.players[0])} <b data-value>3</b>
            </span>
            <span className="hud-turn">
              turn <b data-value>0</b>
            </span>
            <span className="orange">
              <b data-value>3</b> {playerName(info.players[1])}
            </span>
            <i aria-hidden="true" />
          </div>
          <div className="perspective">
            <div className="board" ref={stage}>
              <canvas ref={canvasRef} role="img" aria-label={`${playerName(info.players[0])} against ${playerName(info.players[1])}`} />
            </div>
          </div>
          <canvas className="lead-chart" ref={chartRef} onClick={jump} role="img" aria-label="Who was ahead on each turn" />
          <p className="hint">
            Who is ahead, turn by turn. Click to jump there, or{" "}
            <Link href={`/replays/${info.id}/`}>open the full viewer</Link>.
          </p>
        </div>
      </div>
    </section>
  );
}
