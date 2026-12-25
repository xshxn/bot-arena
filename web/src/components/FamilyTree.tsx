"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { familyTree } from "@/lib/family";
import { botName } from "@/lib/names";
import type { Bot } from "@/lib/types";

const WORDS = { first: "first version", kept: "kept", rejected: "rejected" };

/** One bot's versions. The trunk is what was kept; everything that was rejected is a dead end. */
export function FamilyTree({
  bot,
  ratings,
  range,
  chosen,
  onPoint,
  onChoose,
}: {
  bot: Bot;
  ratings: [number, number][];
  range: [number, number];
  chosen?: number;
  onPoint?: (version: number) => void;
  onChoose?: (version: number) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [seen, setSeen] = useState(false);
  const { nodes, branches } = familyTree(bot, new Map(ratings), range);

  useEffect(() => {
    if (!box.current) return;
    const watcher = new IntersectionObserver(([entry]) => entry.isIntersecting && setSeen(true), { threshold: 0.3 });
    watcher.observe(box.current);
    return () => watcher.disconnect();
  }, []);

  return (
    <div className="tree-scroll">
      <div className="tree" ref={box} data-seen={seen} data-author={bot.author}>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          {branches
            .toSorted((a, b) => Number(a.state === "kept") - Number(b.state === "kept"))
            .map((branch) => (
              <path key={branch.version} d={branch.path} data-state={branch.state} data-on={branch.version === chosen} />
            ))}
        </svg>
        {nodes.map((node) => (
          <Link
            key={node.version}
            href={`/evolution/${bot.bot}/?v=${node.version}`}
            scroll={!onChoose}
            className="tree-node"
            data-state={node.state}
            aria-current={node.version === chosen ? "true" : undefined}
            aria-label={`${botName(bot.bot)} v${node.version}${node.rating === null ? "" : ` ${node.rating.toFixed(0)} rating`}, ${WORDS[node.state]}`}
            style={{ left: `${node.x}%`, top: `${node.y}%`, transitionDelay: `${node.x * 11}ms` }}
            onPointerEnter={() => onPoint?.(node.version)}
            onFocus={() => onPoint?.(node.version)}
            onClick={(event) => {
              if (!onChoose || event.ctrlKey || event.metaKey || event.shiftKey) return;
              event.preventDefault();
              onChoose(node.version);
            }}
          >
            <span>v{node.version}</span>{" "}
            {node.rating !== null && <small>{node.rating.toFixed(0)}</small>}
          </Link>
        ))}
      </div>
    </div>
  );
}
