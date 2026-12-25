import type { Metadata } from "next";
import { MatchGrid } from "@/components/MatchGrid";
import { getReplays } from "@/lib/data";

export const metadata: Metadata = { title: "Matches" };

export default function Replays() {
  return (
    <div className="page">
      <h1>Matches</h1>
      <p className="intro">
        The most dramatic ones of the season. Hover over a board for a preview, or click it to watch the whole match.
      </p>
      <MatchGrid replays={getReplays()} />
    </div>
  );
}
