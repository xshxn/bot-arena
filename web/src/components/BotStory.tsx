"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { playerName, sentence } from "@/lib/names";
import type { Bot, ReplayInfo } from "@/lib/types";
import { CodeChange } from "./CodeChange";
import { Duel } from "./Duel";
import { FamilyTree } from "./FamilyTree";

/** A bot's tree, and everything about the chosen version below it. */
export function BotStory({
  bot,
  ratings,
  range,
  replays,
}: {
  bot: Bot;
  ratings: [number, number][];
  range: [number, number];
  replays: ReplayInfo[];
}) {
  const [chosen, setChosen] = useState(bot.current);
  const at = Math.max(0, bot.versions.findIndex((v) => v.version === chosen));
  const version = bot.versions[at];
  const verdict = version.verdict;
  const rating = new Map(ratings).get(chosen);
  const watch = replays.filter((r) => r.players.some((p) => p.bot === bot.bot && p.version === chosen));

  useEffect(() => {
    const wanted = Number(new URLSearchParams(window.location.search).get("v"));
    if (bot.versions.some((v) => v.version === wanted)) setChosen(wanted);
  }, [bot]);

  const choose = (next: number) => {
    setChosen(next);
    window.history.replaceState(null, "", `?v=${next}`);
  };
  const [before, after] = [bot.versions[at - 1], bot.versions[at + 1]];

  return (
    <div data-author={bot.author}>
      <FamilyTree bot={bot} ratings={ratings} range={range} chosen={chosen} onChoose={choose} />
      <p className="tree-key">
        The higher a version, the better its rating, which is the number next to it. Rejected ones hang below the
        version they came from, and the deeper they hang, the more clearly they lost to it.
      </p>

      <article className="story-version" key={chosen}>
        <header>
          <h2>Version {chosen}</h2>
          <p data-state={verdict ? (verdict.accepted ? "kept" : "rejected") : "first"}>
            {verdict ? (verdict.accepted ? "Kept" : "Rejected") : "Where it started"}
            {rating !== undefined && `, rated ${rating.toFixed(1)}`}
          </p>
          <div className="story-steps">
            <button type="button" disabled={!before} onClick={() => before && choose(before.version)}>
              Earlier
            </button>
            <button type="button" disabled={!after} onClick={() => after && choose(after.version)}>
              Later
            </button>
          </div>
        </header>

        {verdict ? (
          <div className="story-ideas">
            <section>
              <h3>Why it thinks it loses</h3>
              <p>{sentence(version.hypothesis)}</p>
            </section>
            <section>
              <h3>What it changed</h3>
              <p>{sentence(version.change) || "It didn't say."}</p>
            </section>
          </div>
        ) : (
          <div className="story-ideas">
            <section>
              <h3>Its strategy</h3>
              <p>{sentence(version.strategy)}</p>
            </section>
          </div>
        )}

        {verdict && (
          <section className="story-verdict">
            <div>
              <h3>Did it help?</h3>
              <p>
                It won {verdict.wins} of {verdict.wins + verdict.losses + verdict.draws} matches against version{" "}
                {version.parent}. Ruling out luck took {verdict.needed}, the square with the outline.
              </p>
              {verdict.wins >= verdict.needed && (
                <p>
                  In the same matches against the other bots, it won {verdict.better} that version {version.parent}{" "}
                  didn&apos;t, and failed to win {verdict.worse} that version {version.parent} won.
                  {!verdict.accepted && " That was too many, so it was rejected."}
                </p>
              )}
            </div>
            <Duel wins={verdict.wins} losses={verdict.losses} needed={verdict.needed} />
          </section>
        )}

        {watch.length > 0 && (
          <p className="story-watch">
            {watch.map((replay) => (
              <Link key={replay.id} href={`/replays/${replay.id}/`}>
                Watch {replay.players.map(playerName).join(" against ")}
              </Link>
            ))}
          </p>
        )}

        <section>
          <h3>{version.parent === null ? "The code" : "The code it changed"}</h3>
          <CodeChange bot={bot.bot} version={chosen} parent={version.parent} />
        </section>
      </article>
    </div>
  );
}
