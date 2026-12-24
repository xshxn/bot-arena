"use client";

import { useEffect, useRef, useState } from "react";
import { sentence } from "@/lib/names";
import type { BotVersion } from "@/lib/types";

/** The 100 games between a new version and the old one, as squares that fill up when seen. */
function Duel({ wins, losses }: { wins: number; losses: number }) {
  const box = useRef<HTMLDivElement>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (!box.current) return;
    const watcher = new IntersectionObserver(([entry]) => entry.isIntersecting && setSeen(true), { threshold: 0.4 });
    watcher.observe(box.current);
    return () => watcher.disconnect();
  }, []);
  const total = wins + losses;
  return (
    <div className="duel" ref={box} data-seen={seen} role="img" aria-label={`${wins} wins and ${losses} losses`}>
      {Array.from({ length: total }, (_, i) => (
        <i key={i} data-won={i < wins} style={{ transitionDelay: `${i * 12}ms` }} />
      ))}
    </div>
  );
}

/** What happens to a bot in one generation, with a real example. The cards stack while scrolling. */
export function Loop({ version, bot }: { version: BotVersion; bot: string }) {
  const verdict = version.verdict;
  if (!verdict) return null;
  const cards = [
    {
      name: "Play",
      text: "The bots meet in about a hundred matches, each one inside its own locked-down container.",
      extra: (
        <div className="lanes" aria-hidden="true">
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <i key={i} style={{ animationDelay: `${i * -0.55}s`, animationDuration: `${2.4 + (i % 3) * 0.7}s` }} />
          ))}
        </div>
      ),
    },
    {
      name: "Study",
      text: "The model gets a report on the matches it lost, and says why it thinks that happened.",
      extra: (
        <blockquote>
          {sentence(version.hypothesis)}
          <cite>
            {bot}, on its first version
          </cite>
        </blockquote>
      ),
    },
    {
      name: "Rewrite",
      text: "Then it changes its own code to fix that one weakness.",
      extra: (
        <blockquote>
          {sentence(version.change)}
          <cite>
            {bot}, version {version.version}
          </cite>
        </blockquote>
      ),
    },
    {
      name: "Prove it",
      text: `The new version replaces the old one only if a hundred matches show it's better. This one won ${verdict.wins}.`,
      extra: <Duel wins={verdict.wins} losses={verdict.losses} />,
    },
  ];
  return (
    <div className="cards">
      {cards.map((card, i) => (
        <article key={card.name} className="card" style={{ "--i": i } as React.CSSProperties}>
          <div>
            <h3>{card.name}</h3>
            <p>{card.text}</p>
          </div>
          {card.extra}
        </article>
      ))}
    </div>
  );
}
