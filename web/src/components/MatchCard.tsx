"use client";

import { useEffect, useRef } from "react";
import { fitCanvas, loadMatch, type Match } from "@/lib/match";
import { playerName } from "@/lib/names";
import type { ReplayInfo } from "@/lib/types";

const KINDS = { comeback: "Comeback", closest: "Close match", upset: "Upset", evolution: "Old against new" };

/** Shows how a match ended, and plays it while the pointer (or keyboard focus) is on it. */
export function MatchCard({ info }: { info: ReplayInfo }) {
  const card = useRef<HTMLButtonElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const element = card.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx || !element) return;
    let match: Match | null = null;
    let frame = 0;
    let gone = false;

    const still = () => match?.draw(ctx, fitCanvas(canvas).width, match.turns);
    const watcher = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        watcher.disconnect();
        loadMatch(info.id).then(
          (loaded) => {
            if (gone) return;
            match = loaded;
            still();
          },
          () => element.setAttribute("data-failed", "true"),
        );
      },
      { rootMargin: "200px" },
    );
    watcher.observe(element);

    const play = () => {
      if (!match || frame) return;
      const began = performance.now();
      const loop = (now: number) => {
        if (!match) return;
        const time = ((now - began) / 1000) * 40; // turns per second
        match.draw(ctx, fitCanvas(canvas).width, Math.min(time, match.turns));
        frame = time < match.turns ? requestAnimationFrame(loop) : 0;
      };
      frame = requestAnimationFrame(loop);
    };
    const stop = () => {
      cancelAnimationFrame(frame);
      frame = 0;
      still();
    };
    const redraw = new ResizeObserver(() => !frame && still());
    redraw.observe(canvas);
    element.addEventListener("pointerenter", play);
    element.addEventListener("pointerleave", stop);
    element.addEventListener("focus", play);
    element.addEventListener("blur", stop);
    return () => {
      gone = true;
      cancelAnimationFrame(frame);
      watcher.disconnect();
      redraw.disconnect();
      element.removeEventListener("pointerenter", play);
      element.removeEventListener("pointerleave", stop);
      element.removeEventListener("focus", play);
      element.removeEventListener("blur", stop);
    };
  }, [info.id]);

  const names = info.players.map(playerName);
  return (
    <button type="button" className="match-card" ref={card}>
      <canvas ref={canvasRef} aria-hidden="true" />
      <span className="match-kind">{KINDS[info.kind]}</span>
      <span className="match-score">
        <span className="blue">
          {names[0]} <b>{info.scores[0]}</b>
        </span>
        <span className="orange">
          <b>{info.scores[1]}</b> {names[1]}
        </span>
      </span>
      <span className="match-reason">{info.reason}</span>
    </button>
  );
}
