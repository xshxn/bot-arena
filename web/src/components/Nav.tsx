"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";

const LINKS = [
  ["/play/", "Play"],
  ["/replays/", "Matches"],
  ["/leaderboard/", "Ranking"],
  ["/evolution/", "Evolution"],
  ["/experiments/", "Experiments"],
] as const;

export function Nav() {
  const path = usePathname();
  const bar = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const update = () => {
      const room = document.documentElement.scrollHeight - window.innerHeight;
      bar.current?.style.setProperty("--read", String(room > 0 ? window.scrollY / room : 0));
    };
    update();
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => {
      window.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, [path]);

  return (
    <>
      <div className="progress" ref={bar} aria-hidden="true" />
      <header className="nav">
        <Link href="/" className="logo" aria-label="Bot Arena, home">
          <span className="logo-mark" aria-hidden="true">
            <i />
            <i />
            <i />
            <i />
          </span>
          Bot Arena
        </Link>
        <nav aria-label="Main">
          {LINKS.map(([href, label]) => (
            <Link key={href} href={href} aria-current={path.startsWith(href) ? "page" : undefined}>
              {label}
            </Link>
          ))}
        </nav>
      </header>
    </>
  );
}
