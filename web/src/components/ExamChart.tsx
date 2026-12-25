"use client";

import { useState } from "react";
import { botName } from "@/lib/names";
import { RUNS, type Experiments, type RunName } from "@/lib/types";
import { CountUp } from "./CountUp";

const ORDER = Object.keys(RUNS) as RunName[];
const CLEAR = 0.05;

/** How each bot did against opponents it never met, before and after. Switching runs moves the bars,
 *  and a mark stays where the control run ended. */
export function ExamChart({ runs }: { runs: Experiments }) {
  const [run, setRun] = useState<RunName>("control");
  const sum = (key: "before" | "after" | "games") => runs[run].reduce((total, r) => total + r[key], 0);
  return (
    <div className="exam">
      <div className="run-tabs" role="group" aria-label="Run">
        {ORDER.map((name) => (
          <button key={name} type="button" aria-pressed={run === name} onClick={() => setRun(name)}>
            <b>{RUNS[name].title}</b>
            <span>{RUNS[name].text}</span>
          </button>
        ))}
      </div>
      <div className="exam-body">
        <p className="exam-total">
          <b>
            <CountUp key={run} value={sum("after")} />
          </b>
          of {sum("games")} exam games won, up from {sum("before")}
        </p>
        <ul>
          {runs[run].map((result, i) => {
            const control = runs.control[i].after;
            const gap = result.after - control;
            const place = (won: number) => `${(won / result.games) * 100}%`;
            const clear = result.after > result.before && result.chance < CLEAR;
            return (
              <li key={result.bot} data-author={result.model}>
                <span>{botName(result.bot)}</span>
                <div
                  className="exam-track"
                  role="img"
                  aria-label={`${result.before} of ${result.games} games won at first, ${result.after} at the end${clear ? "" : ", no clear difference"}`}
                >
                  <i className="exam-gain" style={{ left: place(result.before), right: `calc(100% - ${place(result.after)})` }} />
                  <i className="exam-start" style={{ left: place(result.before) }} />
                  <i className="exam-end" data-clear={clear} style={{ left: place(result.after) }} />
                  {run !== "control" && <i className="exam-control" style={{ left: place(control) }} />}
                </div>
                <b>{result.after}</b>
                <small>{run === "control" ? `from ${result.before}` : gap === 0 ? "same as A" : `${gap > 0 ? "+" : "−"}${Math.abs(gap)} against A`}</small>
              </li>
            );
          })}
        </ul>
        <p className="exam-key">
          <i className="exam-start" /> first version <i className="exam-end" data-clear="true" /> last version, clearly
          stronger <i className="exam-end" data-clear="false" /> no clear difference <i className="exam-control" /> where
          run A ended
        </p>
      </div>
    </div>
  );
}
