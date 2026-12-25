"use client";

import { useState } from "react";
import { authorName, botName } from "@/lib/names";
import { type Experiments, RUNS, type RunName } from "@/lib/types";

const MOST_CENTS = 1.8;
const MOST_GAMES = 80;

/** What each bot gained against what its rewrites cost. Point at a dot to see which one it is. */
export function CostPlot({ runs }: { runs: Experiments }) {
  const dots = (Object.keys(RUNS) as RunName[]).flatMap((run) =>
    runs[run].map((result) => ({ run, ...result, gain: result.after - result.before })),
  );
  const models = [...new Set(dots.map((dot) => dot.model))].map((model) => {
    const own = dots.filter((dot) => dot.model === model);
    const mean = (key: "gain" | "cents") => own.reduce((sum, dot) => sum + dot[key], 0) / own.length;
    return { model, gain: mean("gain"), cents: mean("cents") };
  });
  const [chosen, setChosen] = useState<number | null>(null);
  const dot = chosen === null ? null : dots[chosen];
  const place = (cents: number, gain: number) => ({
    left: `${(cents / MOST_CENTS) * 100}%`,
    bottom: `${(gain / MOST_GAMES) * 100}%`,
  });

  const nearest = (event: React.PointerEvent<HTMLDivElement>) => {
    const area = event.currentTarget.getBoundingClientRect();
    const away = dots.map(({ cents, gain }) =>
      Math.hypot(
        event.clientX - area.left - (cents / MOST_CENTS) * area.width,
        area.bottom - event.clientY - (gain / MOST_GAMES) * area.height,
      ),
    );
    const best = away.indexOf(Math.min(...away));
    setChosen(away[best] < 40 ? best : null);
  };

  return (
    <div className="cost">
      <div className="cost-models">
        {models.map(({ model, gain, cents }) => (
          <p key={model} data-author={model}>
            <b>{authorName(model)}</b>
            {gain.toFixed(0)} more games won per bot, for {cents.toFixed(2)} cents
          </p>
        ))}
        <p className="cost-now" role="status">
          {dot
            ? `${botName(dot.bot)} in run ${RUNS[dot.run].letter}: ${dot.gain} more games for ${dot.cents.toFixed(2)} cents`
            : "Each dot is one bot in one run, and each cross is a model's average."}
        </p>
      </div>
      <div className="cost-frame">
        <span className="cost-y">more exam games won</span>
        <div
          className="cost-plot"
          role="img"
          aria-label="Games gained by each bot against the cost of its rewrites"
          onPointerMove={nearest}
          onPointerDown={nearest}
          onPointerLeave={() => setChosen(null)}
        >
          {[0, 20, 40, 60, 80].map((games) => (
            <span key={games} className="cost-line" style={{ bottom: `${(games / MOST_GAMES) * 100}%` }}>
              {games}
            </span>
          ))}
          {[0, 0.5, 1, 1.5].map((cents) => (
            <span key={cents} className="cost-tick" style={{ left: `${(cents / MOST_CENTS) * 100}%` }}>
              {cents}¢
            </span>
          ))}
          {models.map(({ model, gain, cents }) => (
            <i key={model} className="cost-mean" data-author={model} style={place(cents, gain)} />
          ))}
          {dots.map((d, i) => (
            <i
              key={`${d.run}${d.bot}`}
              className="cost-dot"
              data-author={d.model}
              data-on={i === chosen}
              style={place(d.cents, d.gain)}
            />
          ))}
        </div>
      </div>
    </div>
  );
}
