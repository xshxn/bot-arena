"use client";

import { useEffect, useRef, useState } from "react";
import { compare, readBot, tryOut } from "@/lib/arena";
import { IMPROVEMENTS, type MyBot, type Reply, writeBot } from "@/lib/builder";
import { judgeSeries, type NewVersion, nextVersion, settleVersion, tallyOf } from "@/lib/improve";
import { authorName } from "@/lib/names";
import { loadCodes } from "./Play";
import { type Step, show, Workshop } from "./Workshop";

const TRIES = 2;
const GAMES = 20;

/** After a loss: the model reads why its bot lost and writes a new version. That one plays against
 *  the old one, and the visitor decides which to keep. */
export function Improve({
  bot,
  report,
  open,
  onBusy,
  onSpent,
  onChoose,
}: {
  bot: MyBot;
  report: string;
  open: boolean;
  onBusy: (busy: boolean) => void;
  onSpent: (left: number) => void;
  onChoose: (bot: MyBot) => void;
}) {
  const [hint, setHint] = useState("");
  const [steps, setSteps] = useState<Step[]>([]);
  const [state, setState] = useState<"ask" | "working" | "choose">("ask");
  const [fresh, setFresh] = useState<NewVersion | null>(null);
  const [games, setGames] = useState<("new" | "old" | null)[]>([]);
  const [error, setError] = useState("");
  const paper = useRef<HTMLPreElement>(null);
  const progress = useRef<HTMLOListElement>(null);

  const left = bot.left ?? IMPROVEMENTS;
  const model = authorName(bot.model);

  // Until the visitor has chosen, leaving would throw away a version that is already paid for.
  useEffect(() => {
    if (state === "ask") return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [state]);

  const begin = (text: string) => setSteps((all) => [...all, { text, state: "running" }]);
  const end = (result: "good" | "bad", text: string) => setSteps((all) => [...all.slice(0, -1), { text, state: result }]);
  const move = (share: number) => progress.current?.style.setProperty("--done", String(share));

  const write = async (): Promise<NewVersion> => {
    const lost = { idea: bot.idea, code: bot.code, notes: (bot.notes ?? []).join("\n"), report, hint: hint.trim() };
    let reply: Reply | null = null;
    let problem = "";
    for (let attempt = 1; attempt <= TRIES; attempt++) {
      begin(attempt === 1 ? `${model} is studying the match and rewriting ${bot.name}` : `${model} is fixing the new version`);
      const more: Record<string, string> = reply ? { reply: reply.text, problem } : {};
      reply = await writeBot(`/api/bots/${bot.id}/improve`, { ...lost, ...more }, (...now) => show(paper.current, ...now));
      if (reply.left !== null) onSpent(reply.left);
      const draft = await readBot(reply.text, reply.truncated);
      if (draft.problem !== undefined) {
        problem = draft.problem;
        end("bad", problem);
        continue;
      }
      if (draft.code.trim() === bot.code.trim()) {
        problem = "Your new version is exactly the same as the old one. Change the code.";
        end("bad", problem);
        continue;
      }
      end("good", "New version written");
      begin("Playing 4 test matches against a bot that moves at random");
      move(0);
      const trial = await tryOut(draft.code, (await loadCodes()).random_bot, (_, turn) => move((turn + 1) / 1200));
      if (trial.problem === null) {
        end("good", `Won ${trial.wins} of 4 test matches`);
        return nextVersion(bot, draft);
      }
      problem = trial.problem;
      end("bad", problem);
    }
    throw new Error(`The new version didn't work, so ${bot.name} stays as it is.`);
  };

  const improve = async () => {
    setState("working");
    onBusy(true);
    setError("");
    setSteps([]);
    setGames([]);
    setFresh(null);
    show(paper.current, "");
    try {
      const version = await write();
      setFresh(version);
      begin(`Playing ${GAMES} matches against the old version`);
      move(0);
      await compare(bot.code, version.code, GAMES, (winner, played) => {
        setGames((all) => [...all, winner]);
        move(played / GAMES);
      });
      end("good", `Played ${GAMES} matches against the old version`);
      setState("choose");
    } catch (problem) {
      setSteps((all) => all.filter((step) => step.state !== "running"));
      setError(problem instanceof Error ? problem.message : String(problem));
      setFresh(null);
      setState("ask");
      onBusy(false);
    }
  };

  const { won, lost, drawn } = tallyOf(games);
  const choose = (kept: boolean) => {
    if (!fresh) return;
    onBusy(false);
    onChoose(settleVersion(bot, fresh, { won, lost, drawn }, kept));
  };

  return (
    <section className="improve" id="improve" data-author={bot.model} aria-labelledby="improve-title">
      <h2 id="improve-title" tabIndex={-1}>{bot.name} lost</h2>
      <div className="improve-body">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            improve();
          }}
        >
          <p>
            {model} can read a report on the match, work out what went wrong and rewrite {bot.name}. The new version then plays{" "}
            {GAMES} matches against the old one, and you decide which to keep.
          </p>
          {state !== "choose" && (
            <>
              <fieldset disabled={state !== "ask" || left === 0 || !open}>
                <label htmlFor="hint">Any advice for it?</label>
                <textarea
                  id="hint"
                  rows={2}
                  maxLength={300}
                  value={hint}
                  placeholder="You can leave this empty."
                  onChange={(event) => setHint(event.target.value)}
                />
              </fieldset>
              <div className="builder-go">
                <button type="submit" className="call" disabled={state !== "ask" || left === 0 || !open}>
                  {state === "working" ? "Improving" : `Improve ${bot.name}`}
                </button>
                <p role="status">
                  {left === 0
                    ? `${bot.name} has used all ${IMPROVEMENTS} improvements. It can still fight.`
                    : open
                      ? `${left} of ${IMPROVEMENTS} improvements left`
                      : "Bots can't be improved right now. Try again tomorrow."}
                </p>
              </div>
            </>
          )}
          {error && (
            <p className="builder-error" role="alert">
              {error}
            </p>
          )}
          {fresh && (
            <dl className="improve-idea">
              {fresh.hypothesis && (
                <>
                  <dt>Why it lost, according to {model}</dt>
                  <dd>{fresh.hypothesis}</dd>
                </>
              )}
              {fresh.change && (
                <>
                  <dt>What it changed</dt>
                  <dd>{fresh.change}</dd>
                </>
              )}
            </dl>
          )}
          {fresh && (
            <div className="versions">
              <p role="status">
                <b>
                  {won} : {lost}
                </b>{" "}
                new against old{drawn > 0 && `, ${drawn} drawn`}
              </p>
              <div aria-hidden="true">
                {Array.from({ length: GAMES }, (_, i) => (
                  <i key={i} data-winner={i < games.length ? String(games[i]) : undefined} />
                ))}
              </div>
            </div>
          )}
          {state === "choose" && (
            <>
              <p className="versions-verdict">{judgeSeries({ won, lost, drawn })}</p>
              <div className="builder-go">
                <button type="button" className={won > lost ? "call" : "call quiet"} onClick={() => choose(true)}>
                  Keep the new version
                </button>
                <button type="button" className={won > lost ? "call quiet" : "call"} onClick={() => choose(false)}>
                  Keep the old one
                </button>
              </div>
            </>
          )}
        </form>
        <Workshop
          steps={steps}
          busy={state === "working"}
          paper={paper}
          progress={progress}
          empty="The new version will appear here while the model writes it."
        />
      </div>
    </section>
  );
}
