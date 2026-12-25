"use client";

import { useEffect, useRef } from "react";
import { fitCanvas, prefersCalm, TEAM } from "@/lib/match";

type Walker = { x: number; y: number; fromX: number; fromY: number; dx: number; dy: number; who: 0 | 1 };

const TICK = 130; // ms between two steps
const STEPS = [
  [1, 0],
  [-1, 0],
  [0, 1],
  [0, -1],
] as const;

/** The game as a background: two teams fight over the whole screen, and the visitor paints for
 *  orange by moving the pointer. A click sends out a wave. */
export function PaintField() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const scoreRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const calm = prefersCalm();
    let columns = 0;
    let rows = 0;
    let cell = 40;
    let owner = new Int8Array(0);
    let heat = new Float32Array(0); // 1 when just painted, then fading
    let walkers: Walker[] = [];
    let waves: { x: number; y: number; born: number }[] = [];
    let visible = true;
    let ready = false;
    let frame = 0;
    let lastTick = 0;
    let lastDraw = 0;
    let shown = ""; // the score on the page; changing it costs a layout, so only when it changed

    const paint = (x: number, y: number, who: 0 | 1) => {
      if (x < 0 || y < 0 || x >= columns || y >= rows) return;
      const i = x + y * columns;
      if (owner[i] !== who) heat[i] = 1;
      owner[i] = who;
    };

    const setUp = () => {
      const { width, height } = fitCanvas(canvas);
      cell = width < 700 ? 30 : 44;
      columns = Math.ceil(width / cell);
      rows = Math.ceil(height / cell);
      owner = new Int8Array(columns * rows).fill(-1);
      heat = new Float32Array(columns * rows);
      walkers = Array.from({ length: Math.round((columns * rows) / 42) }, (_, i) => {
        const who = (i % 2) as 0 | 1;
        const x = Math.floor((who === 0 ? 0.3 : 0.7) * columns + (Math.random() - 0.5) * columns * 0.6);
        const y = Math.floor(Math.random() * rows);
        return { x, y, fromX: x, fromY: y, dx: who ? -1 : 1, dy: 0, who };
      });
      // Start in the middle of a match, not with an empty board.
      for (let i = 0; i < 26; i++) tick();
      heat.fill(0);
    };

    const tick = () => {
      for (const w of walkers) {
        w.fromX = w.x;
        w.fromY = w.y;
        let best = -1;
        let choice: readonly [number, number] = [0, 0];
        for (const [dx, dy] of STEPS) {
          const x = w.x + dx;
          const y = w.y + dy;
          if (x < 0 || y < 0 || x >= columns || y >= rows) continue;
          const there = owner[x + y * columns];
          const value =
            (there === w.who ? 0 : there < 0 ? 2 : 3) + (dx === w.dx && dy === w.dy ? 1.2 : 0) + Math.random() * 2;
          if (value > best) [best, choice] = [value, [dx, dy]];
        }
        [w.dx, w.dy] = choice;
        w.x += w.dx;
        w.y += w.dy;
        paint(w.x, w.y, w.who);
      }
    };

    const draw = (now: number) => {
      const { width, height } = fitCanvas(canvas);
      ctx.fillStyle = "#07080b";
      ctx.fillRect(0, 0, width, height);
      const score = [0, 0];
      for (let y = 0; y < rows; y++) {
        for (let x = 0; x < columns; x++) {
          const i = x + y * columns;
          const who = owner[i];
          if (who < 0) {
            ctx.globalAlpha = 1;
            ctx.fillStyle = "#0e1016";
            ctx.fillRect(x * cell + 1, y * cell + 1, cell - 2, cell - 2);
            continue;
          }
          score[who]++;
          ctx.globalAlpha = 0.8;
          ctx.fillStyle = TEAM[who];
          const grow = heat[i] * cell * 0.3;
          ctx.fillRect(x * cell + 1 + grow, y * cell + 1 + grow, cell - 2 - 2 * grow, cell - 2 - 2 * grow);
          heat[i] = Math.max(0, heat[i] - 0.09);
        }
      }
      const part = calm ? 1 : Math.min(1, (now - lastTick) / TICK);
      ctx.globalAlpha = 1;
      for (const w of walkers) {
        const x = (w.fromX + (w.x - w.fromX) * part + 0.5) * cell;
        const y = (w.fromY + (w.y - w.fromY) * part + 0.5) * cell;
        ctx.fillStyle = "#fff";
        ctx.beginPath();
        ctx.roundRect(x - cell * 0.2, y - cell * 0.2, cell * 0.4, cell * 0.4, cell * 0.1);
        ctx.fill();
      }
      const box = scoreRef.current;
      if (box && shown !== score.join()) {
        shown = score.join();
        const [blue, orange] = box.querySelectorAll("b");
        blue.textContent = String(score[0]);
        orange.textContent = String(score[1]);
        box.style.setProperty("--share", String(score[0] / Math.max(1, score[0] + score[1])));
      }
    };

    const loop = (now: number) => {
      frame = visible && !document.hidden ? requestAnimationFrame(loop) : 0;
      if (now - lastDraw < 30) return; // about 30 pictures a second are enough
      lastDraw = now;
      if (!calm && now - lastTick >= TICK) {
        tick();
        lastTick = now;
      }
      waves = waves.filter((wave) => {
        const radius = (now - wave.born) / 45;
        for (let y = Math.floor(wave.y - radius); y <= wave.y + radius; y++) {
          for (let x = Math.floor(wave.x - radius); x <= wave.x + radius; x++) {
            if (Math.hypot(x - wave.x, y - wave.y) <= radius) paint(x, y, 1);
          }
        }
        return radius < 8;
      });
      draw(now);
    };
    const wake = () => {
      if (ready && !frame && visible && !document.hidden) frame = requestAnimationFrame(loop);
    };

    let last: [number, number] | null = null;
    const at = (event: PointerEvent): [number, number] => {
      const box = canvas.getBoundingClientRect();
      return [Math.floor((event.clientX - box.left) / cell), Math.floor((event.clientY - box.top) / cell)];
    };
    const move = (event: PointerEvent) => {
      const [x, y] = at(event);
      const [fromX, fromY] = last ?? [x, y];
      const steps = Math.max(1, Math.abs(x - fromX), Math.abs(y - fromY));
      for (let i = 0; i <= steps; i++) {
        paint(Math.round(fromX + ((x - fromX) * i) / steps), Math.round(fromY + ((y - fromY) * i) / steps), 1);
      }
      last = [x, y];
    };
    const press = (event: PointerEvent) => {
      const [x, y] = at(event);
      waves.push({ x, y, born: performance.now() });
    };
    const leave = () => {
      last = null;
    };

    // One picture at once. The movement waits until the page is ready, which helps slow phones.
    setUp();
    draw(performance.now());
    const start = () => {
      ready = true;
      wake();
    };
    const idle = "requestIdleCallback" in window;
    const waiting = idle ? requestIdleCallback(start, { timeout: 1500 }) : window.setTimeout(start, 300);
    const area = canvas.parentElement ?? canvas;
    let width = canvas.clientWidth;
    const resized = new ResizeObserver(() => {
      // Phones change the height while scrolling, which shouldn't restart the match.
      if (canvas.clientWidth !== width || Math.ceil(canvas.clientHeight / cell) > rows) {
        width = canvas.clientWidth;
        setUp();
      }
    });
    resized.observe(canvas);
    const watcher = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      wake();
    });
    watcher.observe(canvas);
    document.addEventListener("visibilitychange", wake);
    area.addEventListener("pointermove", move);
    area.addEventListener("pointerdown", press);
    area.addEventListener("pointerleave", leave);
    return () => {
      cancelAnimationFrame(frame);
      if (idle) cancelIdleCallback(waiting);
      else clearTimeout(waiting);
      resized.disconnect();
      watcher.disconnect();
      document.removeEventListener("visibilitychange", wake);
      area.removeEventListener("pointermove", move);
      area.removeEventListener("pointerdown", press);
      area.removeEventListener("pointerleave", leave);
    };
  }, []);

  return (
    <>
      <canvas ref={canvasRef} className="field" aria-hidden="true" />
      <div className="field-score" ref={scoreRef}>
        <span className="blue">
          <b>0</b> bots
        </span>
        <span className="field-bar" aria-hidden="true" />
        <span className="orange">
          you <b>0</b>
        </span>
      </div>
    </>
  );
}
