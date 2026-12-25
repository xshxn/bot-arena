"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { type Played, play, Stuck } from "@/lib/arena";
import { Match } from "@/lib/match";
import type { ReplayInfo } from "@/lib/types";
import { loadCodes } from "./Play";
import { Viewer } from "./Viewer";

export type Fighter = { id: string; name: string; group: string; about: string; code?: string };

const SERIES = 10;
type Live = { match: Match; info: ReplayInfo; names: [string, string]; note: string; key: number };

/** Two bots, one button. The match is worked out in the browser and then shown like any replay. */
export function Fight({
  fighters,
  picks,
  onPick,
}: {
  fighters: Fighter[];
  picks: [string, string];
  onPick: (picks: [string, string]) => void;
}) {
  const [state, setState] = useState<"idle" | "one" | "many">("idle");
  const [live, setLive] = useState<Live | null>(null);
  const [tally, setTally] = useState<(0 | 1 | null)[]>([]);
  const [message, setMessage] = useState("");
  const [turn, setTurn] = useState(0);
  const stage = useRef<HTMLDivElement>(null);

  const chosen = picks.map((id) => fighters.find((fighter) => fighter.id === id) ?? fighters[0]) as [Fighter, Fighter];
  const groups = useMemo(() => [...new Set(fighters.map((fighter) => fighter.group))], [fighters]);

  // A tally belongs to the two bots that played it.
  useEffect(() => {
    setTally([]);
    setMessage("");
  }, [picks]);

  useEffect(() => {
    if (live) stage.current?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [live]);

  const codeOf = async (fighter: Fighter) => fighter.code ?? (await loadCodes())[fighter.id];
  const start = async (kind: "one" | "many") => {
    setState(kind);
    setMessage("");
    setTurn(-1);
    if (kind === "many") setTally([]);
    const names = chosen.map((fighter) => fighter.name) as [string, string];
    let swapped = false;
    try {
      const codes = await Promise.all(chosen.map(codeOf));
      if (kind === "one") {
        const seed = crypto.getRandomValues(new Uint32Array(1))[0] >> 1;
        const played = await play(codes[0], codes[1], seed, (_, now) => now % 10 === 0 && setTurn(now));
        const note = explain(played, names);
        if (played.replay.frames.length < 2) setMessage(note);
        else setLive({ ...show(played, names), note, key: seed });
      } else {
        const first = crypto.getRandomValues(new Uint32Array(1))[0] >> 2;
        for (let game = 0; game < SERIES; game++) {
          swapped = game % 2 === 1; // both play from both sides, on the same maps
          const pair = swapped ? [codes[1], codes[0]] : codes;
          const { winner } = await play(pair[0], pair[1], first + (game >> 1));
          const won = winner === null ? null : ((swapped ? 1 - winner : winner) as 0 | 1);
          setTally((all) => [...all, won]);
        }
      }
    } catch (error) {
      if (error instanceof Stuck) {
        const who = error.player === null ? null : swapped ? 1 - error.player : error.player;
        setMessage(`${who === null ? "One of the bots" : names[who]} got stuck in the middle of a turn, so the match was stopped.`);
      } else {
        setMessage("The match couldn't be played. Your browser may be too old, or the connection broke off.");
      }
    }
    setState("idle");
  };

  const wins = (who: 0 | 1) => tally.filter((winner) => winner === who).length;
  return (
    <section className="fight">
      <h2>Fight</h2>
      <div className="corners">
        {([0, 1] as const).map((who) => (
          <div key={who} className="corner" data-side={who}>
            <label htmlFor={`corner${who}`}>{who === 0 ? "Blue" : "Orange"}</label>
            <select
              id={`corner${who}`}
              value={chosen[who].id}
              disabled={state !== "idle"}
              onChange={(event) => onPick(who === 0 ? [event.target.value, picks[1]] : [picks[0], event.target.value])}
            >
              {groups.map((group) => (
                <optgroup key={group} label={group}>
                  {fighters
                    .filter((fighter) => fighter.group === group)
                    .map((fighter) => (
                      <option key={fighter.id} value={fighter.id}>
                        {fighter.name}
                      </option>
                    ))}
                </optgroup>
              ))}
            </select>
            <p>{chosen[who].about}</p>
          </div>
        ))}
      </div>
      <div className="fight-go">
        <button type="button" className="call" disabled={state !== "idle"} onClick={() => start("one")}>
          {state === "one" ? (turn < 0 ? "Getting ready" : `Turn ${turn}`) : "Start the match"}
        </button>
        <button type="button" className="call quiet" disabled={state !== "idle"} onClick={() => start("many")}>
          {state === "many" ? "Playing" : `Play ${SERIES} matches`}
        </button>
        <p>Matches run right here, in your browser. The first one takes a few seconds longer.</p>
      </div>
      {(tally.length > 0 || state === "many") && (
        <div className="tally">
          <p role="status">
            <b>
              {wins(0)} : {wins(1)}
            </b>{" "}
            after {tally.length} of {SERIES} matches
          </p>
          <div aria-hidden="true">
            {Array.from({ length: SERIES }, (_, i) => (
              <i key={i} data-winner={i < tally.length ? String(tally[i]) : undefined} />
            ))}
          </div>
        </div>
      )}
      {message && <p className="builder-error">{message}</p>}
      {live && (
        <div className="viewer-page live" ref={stage}>
          <h2 className="viewer-title">
            Your match: <span>{live.note}</span>
          </h2>
          <Viewer key={live.key} info={live.info} live={live}>
            <button type="button" disabled={state !== "idle"} onClick={() => start("one")}>
              Play another
            </button>
          </Viewer>
        </div>
      )}
    </section>
  );
}

function show(played: Played, names: [string, string]) {
  const info: ReplayInfo = {
    id: 0,
    kind: "live",
    reason: "",
    players: names.map((bot) => ({ bot, version: 1, author: "visitor" })) as ReplayInfo["players"],
    scores: played.scores,
    winner: played.winner ?? 0,
    draw: played.winner === null,
  };
  return { info, names, match: new Match({ ...info, ...played.replay }) };
}

function explain(played: Played, names: [string, string]): string {
  const { winner, forfeits, scores } = played;
  if (forfeits.length === 2) return "Both bots kept failing, so nobody wins";
  if (forfeits.length === 1) {
    const [loser] = forfeits;
    return `${names[loser]} kept failing and had to give up. Its last error: ${played.last_error[loser]}`;
  }
  if (winner === null) return `A draw, with ${scores[0]} cells each`;
  return `${names[winner]} wins with ${scores[winner]} to ${scores[1 - winner]} cells`;
}
