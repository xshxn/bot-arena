"use client";

import { useEffect, useRef, useState } from "react";

/** The games between a new version and the old one, as squares that fill up when seen. `needed` marks
 *  how many wins it takes to rule out luck. */
export function Duel({ wins, losses, needed }: { wins: number; losses: number; needed?: number }) {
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
        <i key={i} data-won={i < wins} data-needed={i + 1 === needed} style={{ transitionDelay: `${i * 12}ms` }} />
      ))}
    </div>
  );
}
