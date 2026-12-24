"use client";

import { useState } from "react";
import { authorName, botName, sentence } from "@/lib/names";
import type { Bot } from "@/lib/types";

/** Every version of one bot in a row. Pointing at one shows what the model was thinking. */
export function Lineage({ bot }: { bot: Bot }) {
  const [chosen, setChosen] = useState(bot.current);
  const version = bot.versions.find((v) => v.version === chosen) ?? bot.versions[0];
  const state = (accepted: boolean | undefined) =>
    accepted === undefined ? "first" : accepted ? "kept" : "rejected";
  return (
    <section className="lineage" data-author={bot.author}>
      <header>
        <h2>{botName(bot.bot)}</h2>
        <p>{authorName(bot.author)}</p>
      </header>
      <div className="versions" role="group" aria-label={`Versions of ${botName(bot.bot)}`}>
        {bot.versions.map((v) => (
          <button
            key={v.version}
            type="button"
            data-state={state(v.verdict?.accepted)}
            aria-pressed={v.version === chosen}
            onPointerEnter={(event) => event.pointerType === "mouse" && setChosen(v.version)}
            onFocus={() => setChosen(v.version)}
            onClick={() => setChosen(v.version)}
          >
            v{v.version}
          </button>
        ))}
      </div>
      <div className="thought" key={chosen}>
        <p className="thought-state">
          {version.verdict
            ? `Version ${chosen} was ${version.verdict.accepted ? "kept" : "rejected"}: ${version.verdict.wins} wins, ${version.verdict.losses} losses against version ${version.parent}`
            : "The first version"}
        </p>
        <p>{sentence(version.hypothesis ?? version.strategy)}</p>
      </div>
    </section>
  );
}
