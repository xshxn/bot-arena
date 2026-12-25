"use client";

import { useEffect, useRef, useState } from "react";
import { warmUp } from "@/lib/arena";
import { askMe, IMPROVEMENTS, loadBots, type Me, type MyBot, saveBots } from "@/lib/builder";
import { authorName, playerName } from "@/lib/names";
import type { Opponent } from "@/lib/types";
import { Builder } from "./Builder";
import { Fight, type Fighter, type Loss } from "./Fight";
import { Improve } from "./Improve";

let codes: Promise<Record<string, string>> | null = null;

/** The code of the arena's own bots, by name. Loaded once, when the first match starts. */
export function loadCodes(): Promise<Record<string, string>> {
  codes ??= fetch("/arena/bots.json").then(async (answer) => {
    if (!answer.ok) throw new Error(`bots.json: HTTP ${answer.status}`);
    const bots: { bot: string; code: string }[] = await answer.json();
    return Object.fromEntries(bots.map(({ bot, code }) => [bot, code]));
  });
  codes.catch(() => {
    codes = null; // so it can be tried again
  });
  return codes;
}

function goTo(section: "fight" | "improve") {
  // While a model writes, its text scrolls along, and Chrome then gives up on smooth scrolling here.
  const writing = document.querySelector('.workshop[data-busy="true"]') !== null;
  const calm = writing || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const place = document.getElementById(section);
  place?.scrollIntoView({ block: "start", behavior: calm ? "auto" : "smooth" });
  place?.querySelector("h2")?.focus({ preventScroll: true });
}

export function Play({ opponents }: { opponents: Opponent[] }) {
  const [me, setMe] = useState<Me | "asking" | "offline">("asking");
  const [mine, setMine] = useState<MyBot[]>([]);
  const [picks, setPicks] = useState<[string, string]>(["claude-haiku-5-5-2", "collector_bot"]);
  const [warning, setWarning] = useState("");
  const [loss, setLoss] = useState<(Loss & { key: number }) | null>(null);
  const [improving, setImproving] = useState(false);
  const shelf = useRef<MyBot[]>([]); // always the newest, also for work that started a minute ago

  const refresh = () => askMe().then(setMe, () => setMe("offline"));
  useEffect(() => {
    const saved = loadBots();
    shelf.current = saved;
    setMine(saved);
    if (saved.length > 0) setPicks([saved[0].id, "greedy_bot"]);
    refresh();
  }, []);

  const keep = (bots: MyBot[]) => {
    shelf.current = bots;
    setMine(bots);
    setWarning(saveBots(bots) ? "" : "Your browser doesn't let this page save, so your bots are gone when you leave.");
  };
  const add = (bot: MyBot) => {
    keep([bot, ...shelf.current]);
    setPicks([bot.id, "greedy_bot"]);
  };
  const change = (id: string, to: (bot: MyBot) => MyBot) => keep(shelf.current.map((bot) => (bot.id === id ? to(bot) : bot)));
  const remove = (id: string) => {
    keep(shelf.current.filter((bot) => bot.id !== id));
    setPicks(picks.map((pick, i) => (pick === id ? ["claude-haiku-5-5-2", "collector_bot"][i] : pick)) as [string, string]);
  };

  const fighters: Fighter[] = [
    ...mine.map((bot) => ({ id: bot.id, name: bot.name, group: "Your bots", about: bot.strategy, code: bot.code })),
    ...opponents.map((bot) => ({
      id: bot.bot,
      name: playerName(bot),
      group: bot.author === "human" ? "Written by hand" : "Evolved by AI",
      about: bot.about || `Written and rewritten by ${authorName(bot.author)}.`,
    })),
  ];
  const loser = loss && mine.find((bot) => bot.id === loss.bot);
  return (
    <div onPointerDown={() => warmUp()} onFocus={() => warmUp()}>
      <Builder me={me} count={mine.length} onBuilt={add} onAsked={refresh} />
      {warning && <p className="play-warning">{warning}</p>}
      {mine.length > 0 && (
        <section className="shelf">
          <h2>Your bots</h2>
          <ul>
            {mine.map((bot) => (
              <li key={bot.id} data-author={bot.model} data-picked={picks.includes(bot.id)}>
                <h3>{bot.name}</h3>
                <p>
                  {authorName(bot.model)}
                  {(bot.version ?? 1) > 1 && `, version ${bot.version}`}
                  {bot.works ? "" : ", didn't pass its test"}
                </p>
                <p className="shelf-idea">{bot.change || bot.strategy || bot.idea}</p>
                <details>
                  <summary>Its code</summary>
                  <pre>{bot.code}</pre>
                </details>
                <button
                  type="button"
                  disabled={improving}
                  onClick={() => {
                    setPicks([bot.id, picks[1] === bot.id ? "greedy_bot" : picks[1]]);
                    goTo("fight");
                  }}
                >
                  Let it fight
                </button>
                <button
                  type="button"
                  disabled={improving && bot.id === loser?.id}
                  onClick={() => window.confirm(`Delete ${bot.name}? You won't get it back, or another bot instead.`) && remove(bot.id)}
                >
                  Delete
                </button>
              </li>
            ))}
          </ul>
          <p className="shelf-note">After a lost match, the model can improve a bot, up to {IMPROVEMENTS} times. Your bots are saved in this browser only.
            Nobody else can see them.</p>
        </section>
      )}
      <Fight
        fighters={fighters}
        picks={picks}
        onPick={setPicks}
        locked={improving && loser ? `First decide below which version of ${loser.name} to keep.` : ""}
        loser={loser && (loser.left ?? IMPROVEMENTS) > 0 ? loser.name : ""}
        onImprove={() => goTo("improve")}
        onLoss={(next) => setLoss(next && { ...next, key: Date.now() })}
      />
      {loss && loser && (
        <Improve
          key={loss.key}
          bot={loser}
          report={loss.report}
          open={typeof me === "object" && me.open}
          onBusy={setImproving}
          onSpent={(left) => {
            change(loser.id, (bot) => ({ ...bot, left }));
            refresh();
          }}
          onChoose={(chosen) => {
            change(loser.id, (bot) => ({ ...chosen, left: bot.left }));
            setLoss(null);
            goTo("fight");
          }}
        />
      )}
    </div>
  );
}
