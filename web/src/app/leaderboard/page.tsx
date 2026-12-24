import type { Metadata } from "next";
import { Reveal } from "@/components/Reveal";
import { getLeaderboard } from "@/lib/data";
import { authorName, playerName } from "@/lib/names";

export const metadata: Metadata = { title: "Ranking" };

export default function Leaderboard() {
  const table = getLeaderboard();
  const top = table[0].score;
  const bottom = Math.min(...table.map((row) => row.score));
  const authors = [...new Set(table.map((row) => row.author))];
  return (
    <div className="page">
      <h1>Ranking</h1>
      <p className="intro">
        Skill after the latest season, as a cautious estimate: a bot has to prove itself over many matches to climb.
      </p>
      <ul className="legend">
        {authors.map((author) => (
          <li key={author} data-author={author}>
            {authorName(author)}
          </li>
        ))}
      </ul>
      <ol className="ranking">
        {table.map((row, i) => (
          <li key={`${row.bot}-${row.version}`} data-author={row.author}>
            <Reveal>
              <span className="rank">{i + 1}</span>
              <span className="who">{playerName(row)}</span>
              <span className="meter" style={{ "--fill": (row.score - bottom) / (top - bottom) } as React.CSSProperties} />
              <span className="record">
                {row.wins} of {row.wins + row.draws + row.losses} won
              </span>
              <b>{row.score.toFixed(1)}</b>
            </Reveal>
          </li>
        ))}
      </ol>
    </div>
  );
}
