"use client";

import Link from "next/link";
import { useLayoutEffect, useRef, useState } from "react";
import { prefersCalm } from "@/lib/match";
import { playerName } from "@/lib/names";
import type { ReplayInfo, Standing } from "@/lib/types";

const SORTS = {
  score: "Score",
  skill: "Skill estimate",
  humans: "Wins against hand-written bots",
  family: "Bot",
};
type Sort = keyof typeof SORTS;

type Row = Standing & { rank: number; key: string; humans: number };

function order(sort: Sort): (a: Row, b: Row) => number {
  if (sort === "family") {
    return (a, b) =>
      Number(a.author === "human") - Number(b.author === "human") ||
      a.bot.localeCompare(b.bot) ||
      a.version - b.version;
  }
  return (a, b) => b[sort] - a[sort] || a.rank - b.rank;
}

/** The whole season. Rows glide to their new place when sorted, and open to show every opponent. */
export function RankingTable({ table, replays }: { table: Standing[]; replays: ReplayInfo[] }) {
  const [sort, setSort] = useState<Sort>("score");
  const [open, setOpen] = useState<string | null>(null);
  const list = useRef<HTMLOListElement>(null);
  const places = useRef(new Map<string, number>());

  const rows: Row[] = table.map((row, i) => ({
    ...row,
    rank: i + 1,
    key: `${row.bot}@${row.version}`,
    humans: row.against.reduce((sum, record, at) => sum + (record && table[at].author === "human" ? record[0] : 0), 0),
  }));
  const low = Math.min(...rows.map((row) => row.score));
  const high = Math.max(...rows.map((row) => row.skill + 3 * row.uncertainty));
  const at = (value: number) => ((value - low) / (high - low)) * 100;

  // Every row is already in its new place, so let it start from its old one and glide over.
  useLayoutEffect(() => {
    const items = [...(list.current?.children ?? [])] as HTMLElement[];
    const calm = prefersCalm();
    for (const item of items) {
      const key = item.dataset.key ?? "";
      const before = places.current.get(key);
      if (before !== undefined && before !== item.offsetTop && !calm) {
        item.animate([{ transform: `translateY(${before - item.offsetTop}px)` }, { transform: "none" }], {
          duration: 600,
          easing: "cubic-bezier(0.16, 1, 0.3, 1)",
        });
      }
    }
    places.current.clear();
  }, [sort]);

  const change = (next: Sort) => {
    for (const item of (list.current?.children ?? []) as Iterable<HTMLElement>) {
      places.current.set(item.dataset.key ?? "", item.offsetTop);
    }
    setSort(next);
  };

  return (
    <>
      <div className="filters" role="group" aria-label="Sort by">
        {(Object.keys(SORTS) as Sort[]).map((key) => (
          <button key={key} type="button" aria-pressed={key === sort} onClick={() => change(key)}>
            {SORTS[key]}
          </button>
        ))}
      </div>
      <ol className="ranking" ref={list}>
        {rows.toSorted(order(sort)).map((row) => (
          <li key={row.key} data-key={row.key} data-author={row.author} data-open={open === row.key}>
            <button
              type="button"
              className="ranking-row"
              aria-expanded={open === row.key}
              onClick={() => setOpen(open === row.key ? null : row.key)}
            >
              <span className="rank">{row.rank}</span>
              <span className="who">{playerName(row)}</span>
              <span className="range" aria-hidden="true">
                <i style={{ left: `${at(row.score)}%`, right: `${100 - at(row.skill + 3 * row.uncertainty)}%` }} />
                <b style={{ left: `${at(row.skill)}%` }} />
              </span>
              <span className="record">
                {sort === "humans" ? `${row.humans} won` : `${row.wins} of ${row.wins + row.draws + row.losses} won`}
              </span>
              <b className="score">{(sort === "skill" ? row.skill : row.score).toFixed(1)}</b>
            </button>
            {open === row.key && <Opponents row={row} table={table} replays={replays} />}
          </li>
        ))}
      </ol>
    </>
  );
}

function Opponents({ row, table, replays }: { row: Row; table: Standing[]; replays: ReplayInfo[] }) {
  const watch = replays.filter((r) => r.players.some((p) => p.bot === row.bot && p.version === row.version));
  return (
    <div className="opponents">
      <p>
        {row.author === "human" ? (
          row.about
        ) : (
          <Link href={`/evolution/${row.bot}/?v=${row.version}`}>See how {playerName(row)} came about</Link>
        )}
      </p>
      <ul>
        {row.against.map((record, i) => {
          if (!record) return null;
          const [wins, draws, losses] = record;
          const played = wins + draws + losses;
          return (
            <li key={`${table[i].bot}@${table[i].version}`} data-even={wins * 2 === played} data-lost={wins * 2 < played}>
              <span>{playerName(table[i])}</span>
              <b>
                {wins} of {played}
              </b>
              <i aria-hidden="true" style={{ "--fill": wins / played } as React.CSSProperties} />
            </li>
          );
        })}
      </ul>
      {watch.length > 0 && (
        <p>
          Watch it play:{" "}
          {watch.map((replay, i) => (
            <span key={replay.id}>
              {i > 0 && ", "}
              <Link href={`/replays/${replay.id}/`}>
                against{" "}
                {playerName(
                  replay.players[replay.players[0].bot === row.bot && replay.players[0].version === row.version ? 1 : 0],
                )}
              </Link>
            </span>
          ))}
        </p>
      )}
    </div>
  );
}
