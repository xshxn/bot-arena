import type { Metadata } from "next";
import { MatchCard } from "@/components/MatchCard";
import { Reveal } from "@/components/Reveal";
import { getReplays } from "@/lib/data";

export const metadata: Metadata = { title: "Matches" };

export default function Replays() {
  return (
    <div className="page">
      <h1>Matches</h1>
      <p className="intro">The most dramatic ones of the season. Point at a board to play it.</p>
      <div className="match-grid">
        {getReplays().map((info, i) => (
          <Reveal key={info.id} delay={(i % 3) * 70}>
            <MatchCard info={info} />
          </Reveal>
        ))}
      </div>
    </div>
  );
}
