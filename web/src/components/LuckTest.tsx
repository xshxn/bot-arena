"use client";

import { useMemo, useState } from "react";
import { allFlips, asExtreme, type Flip } from "@/lib/luck";
import { botName } from "@/lib/names";
import { type Experiments, RUNS } from "@/lib/types";

const COLUMNS = 21;

/** The test behind "no clear difference", to try out: turn a bot's result around and see where the
 *  total lands among all 64 possible ones. */
export function LuckTest({ runs }: { runs: Experiments }) {
  const [other, setOther] = useState<"strict" | "no-reports">("strict");
  const [flipped, setFlipped] = useState(0);
  const differences = useMemo(() => runs[other].map((result, i) => result.after - runs.control[i].after), [runs, other]);
  const flips = useMemo(() => allFlips(differences), [differences]);
  const real = flips[0].total;
  const extreme = asExtreme(flips);
  const now = flips[flipped];
  const most = Math.max(...flips.map((flip) => flip.total));
  const widest = Math.max(...differences.map(Math.abs));

  const columns = useMemo(() => {
    const result: Flip[][] = Array.from({ length: COLUMNS }, () => []);
    for (const flip of flips.toSorted((a, b) => Math.abs(b.total) - Math.abs(a.total))) {
      result[Math.round(((flip.total / most + 1) / 2) * (COLUMNS - 1))].push(flip);
    }
    return result;
  }, [flips, most]);

  const signed = (n: number) => (n > 0 ? `+${n}` : n < 0 ? `−${-n}` : "0");
  return (
    <div className="luck">
      <div className="filters" role="group" aria-label="Compare">
        {(["strict", "no-reports"] as const).map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={other === name}
            onClick={() => {
              setOther(name);
              setFlipped(0);
            }}
          >
            {RUNS[name].title} against A
          </button>
        ))}
      </div>
      <div className="luck-body">
        <div>
          <ul className="signs">
            {differences.map((difference, i) => {
              const value = flipped & (1 << i) ? -difference : difference;
              const bot = runs.control[i];
              return (
                <li key={bot.bot} data-author={bot.model}>
                  <button
                    type="button"
                    aria-label={`${botName(bot.bot)}: ${signed(value)} games. Turn around`}
                    onClick={() => setFlipped(flipped ^ (1 << i))}
                  >
                    <span>{botName(bot.bot)}</span>
                    <span className="sign-track" aria-hidden="true">
                      <i style={{ transform: `scaleX(${value / widest})` }} />
                    </span>
                    <b>{signed(value)}</b>
                  </button>
                </li>
              );
            })}
          </ul>
          <div className="luck-actions">
            <button type="button" onClick={() => setFlipped(Math.floor(Math.random() * flips.length))}>
              Toss all six
            </button>
            <button type="button" disabled={flipped === 0} onClick={() => setFlipped(0)}>
              Back to the real result
            </button>
          </div>
        </div>
        <div>
          <p className="luck-now" role="status">
            <b>{signed(now.total)}</b> games in total{flipped === 0 ? ", the real result" : ""}
          </p>
          <div className="outcomes" role="img" aria-label={`All ${flips.length} possible totals. ${extreme} are at least as far from zero as the real one.`}>
            {columns.map((column, i) => (
              <div key={i}>
                {column.map((flip) => (
                  <i
                    key={flip.flipped}
                    data-extreme={Math.abs(flip.total) >= Math.abs(real)}
                    data-now={flip.flipped === flipped}
                  />
                ))}
              </div>
            ))}
          </div>
          <p className="outcomes-axis" aria-hidden="true">
            <span>{signed(-most)}</span>
            <span>0</span>
            <span>{signed(most)}</span>
          </p>
          <p>
            Each square is one way the six signs could have fallen. <b>{extreme} of {flips.length}</b> land at least as far
            from zero as the real result, the yellow ones. So luck alone would do this{" "}
            {Math.round((extreme / flips.length) * 100)}% of the time, and that is far too often to call it a real
            difference.
          </p>
        </div>
      </div>
    </div>
  );
}
