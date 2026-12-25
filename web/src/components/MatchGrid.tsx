"use client";

import { useState } from "react";
import { KINDS } from "@/lib/names";
import type { ReplayInfo } from "@/lib/types";
import { MatchCard } from "./MatchCard";
import { Reveal } from "./Reveal";

const FILTERS = { all: "All", comeback: "Comebacks", closest: "Close matches", upset: "Upsets", evolution: KINDS.evolution };

export function MatchGrid({ replays }: { replays: ReplayInfo[] }) {
  const [kind, setKind] = useState<keyof typeof FILTERS>("all");
  const shown = replays.filter((info) => kind === "all" || info.kind === kind);
  return (
    <>
      <div className="filters" role="group" aria-label="Kind of match">
        {(Object.keys(FILTERS) as (keyof typeof FILTERS)[]).map((key) => (
          <button key={key} type="button" aria-pressed={key === kind} onClick={() => setKind(key)}>
            {FILTERS[key]}
          </button>
        ))}
      </div>
      <div className="match-grid">
        {shown.map((info, i) => (
          <Reveal key={info.id} delay={(i % 3) * 70}>
            <MatchCard info={info} />
          </Reveal>
        ))}
      </div>
    </>
  );
}
