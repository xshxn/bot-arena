import type { Metadata } from "next";
import { RankingTable } from "@/components/RankingTable";
import { getLeaderboard, getReplays } from "@/lib/data";
import { authorName } from "@/lib/names";

export const metadata: Metadata = { title: "Ranking" };

export default function Leaderboard() {
  const table = getLeaderboard();
  const authors = [...new Set(table.map((row) => row.author))];
  return (
    <div className="page">
      <h1>Ranking</h1>
      <p className="intro">
        Every bot, and every version that was kept. The square is the best guess of its skill, and the bar shows how
        unsure that is. Bots are ranked by the low end, so they have to prove themselves. Open one to see how it did
        against each opponent.
      </p>
      <ul className="legend">
        {authors.map((author) => (
          <li key={author} data-author={author}>
            {authorName(author)}
          </li>
        ))}
      </ul>
      <RankingTable table={table} replays={getReplays()} />
    </div>
  );
}
