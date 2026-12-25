"use client";

import Link from "next/link";
import { useState } from "react";
import { authorName, botName, sentence } from "@/lib/names";
import type { Bot } from "@/lib/types";
import { FamilyTree } from "./FamilyTree";

/** One bot on the overview: its tree, and the idea behind whichever version is pointed at. */
export function Lineage({
  bot,
  ratings,
  range,
  change,
}: {
  bot: Bot;
  ratings: [number, number][];
  range: [number, number];
  change: string;
}) {
  const [chosen, setChosen] = useState(bot.current);
  const version = bot.versions.find((v) => v.version === chosen) ?? bot.versions[0];
  const verdict = version.verdict;
  return (
    <section className="lineage" data-author={bot.author}>
      <header>
        <h2>
          <Link href={`/evolution/${bot.bot}/`}>{botName(bot.bot)}</Link>
        </h2>
        <p>{authorName(bot.author)}</p>
        <p>{change}</p>
      </header>
      <FamilyTree bot={bot} ratings={ratings} range={range} chosen={chosen} onPoint={setChosen} />
      <div className="thought" key={chosen}>
        <p className="thought-state">
          {verdict
            ? `Version ${chosen} was ${verdict.accepted ? "kept" : "rejected"}: it won ${verdict.wins} of ${verdict.wins + verdict.losses + verdict.draws} against version ${version.parent}`
            : "The first version"}
        </p>
        <p>{sentence(version.hypothesis ?? version.strategy)}</p>
      </div>
    </section>
  );
}
