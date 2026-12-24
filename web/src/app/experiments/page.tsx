import type { Metadata } from "next";

export const metadata: Metadata = { title: "Experiments" };

const RUNS = [
  ["Control", "The normal way: loss reports, and a new version has to beat the old one."],
  ["Stricter test", "A new version must also be clearly better against bots that never change."],
  ["No reports", "The models see only their results, not why they lost."],
];

export default function Experiments() {
  return (
    <div className="page">
      <h1>Experiments</h1>
      <p className="intro">
        Six bots improve three times over, from the same starting point. Only one thing changes each time. The results
        will appear here when all three runs are done.
      </p>
      <ol className="runs">
        {RUNS.map(([name, text]) => (
          <li key={name}>
            <h2>{name}</h2>
            <p>{text}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}
