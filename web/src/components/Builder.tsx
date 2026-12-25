"use client";

import { useEffect, useRef, useState } from "react";
import { readBot, tryOut } from "@/lib/arena";
import { type Me, type MyBot, type Reply, writeBot } from "@/lib/builder";
import { authorName } from "@/lib/names";
import { loadCodes } from "./Play";
import { Turnstile, type TurnstileHandle } from "./Turnstile";

const MODELS = ["claude-haiku-5-5", "gpt-6-luna"];
const TRIES = 3;
const IDEAS = [
  "Collect energy first, build a big army, then flood the board.",
  "Rush the enemy's home and stand on it, so they can't build.",
  "Paint my own half in neat rows and never leave a gap.",
  "Steal cells the enemy just painted, as fast as I can.",
];

type Step = { text: string; state: "running" | "good" | "bad" };

/** Where a visitor describes a bot and watches a model write, test and fix it. */
export function Builder({
  me,
  count,
  onBuilt,
  onAsked,
}: {
  me: Me | "asking" | "offline";
  count: number;
  onBuilt: (bot: MyBot) => void;
  onAsked: () => void;
}) {
  const [model, setModel] = useState(MODELS[0]);
  const [idea, setIdea] = useState("");
  const [name, setName] = useState("");
  const [token, setToken] = useState("");
  const [steps, setSteps] = useState<Step[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const check = useRef<TurnstileHandle>(null);
  const paper = useRef<HTMLPreElement>(null);
  const progress = useRef<HTMLElement>(null);

  // Leaving the page would throw away a bot that is already paid for.
  useEffect(() => {
    if (!busy) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [busy]);

  const begin = (text: string) => setSteps((all) => [...all, { text, state: "running" }]);
  const end = (state: "good" | "bad", text: string) =>
    setSteps((all) => [...all.slice(0, -1), { text, state }]);
  const show = (text: string) => {
    if (!paper.current) return;
    paper.current.textContent = text;
    paper.current.scrollTop = paper.current.scrollHeight;
  };

  const build = async () => {
    const wish = idea.trim();
    setBusy(true);
    setError("");
    setSteps([]);
    show("");
    let best: MyBot | null = null;
    try {
      let reply: Reply | null = null;
      let problem = "";
      for (let attempt = 1; attempt <= TRIES; attempt++) {
        begin(attempt === 1 ? `${authorName(model)} is writing` : `${authorName(model)} is fixing it, try ${attempt} of ${TRIES}`);
        reply = reply
          ? { ...(await writeBot(`/api/bots/${reply.bot}/fix`, { idea: wish, reply: reply.text, problem }, show)), bot: reply.bot }
          : await writeBot("/api/bots", { model, idea: wish, token }, show);
        const draft = await readBot(reply.text, reply.truncated);
        if (draft.problem !== undefined) {
          problem = draft.problem;
          end("bad", problem);
          continue;
        }
        end("good", `Written: ${draft.code.trimEnd().split("\n").length} lines of Python`);

        begin("Playing 4 test matches against a bot that moves at random");
        const example = (await loadCodes()).random_bot;
        const trial = await tryOut(draft.code, example, (_, turn) => {
          progress.current?.style.setProperty("--done", String((turn + 1) / 1200));
        });
        best = {
          id: reply.bot,
          name: name.trim() || `Bot ${count + 1}`,
          model,
          idea: wish,
          strategy: draft.strategy.slice(0, 1000),
          code: draft.code,
          works: trial.problem === null,
        };
        if (trial.problem === null) {
          end("good", `Won ${trial.wins} of 4 test matches`);
          break;
        }
        problem = trial.problem;
        end("bad", problem);
      }
      if (!best) throw new Error(`After ${TRIES} tries there is still no bot that can play. Try a simpler idea.`);
    } catch (problem) {
      setSteps((all) => all.filter((step) => step.state !== "running"));
      setError(problem instanceof Error ? problem.message : String(problem));
    }
    if (best) {
      onBuilt(best);
      setName("");
    }
    setBusy(false);
    check.current?.reset(); // every check only counts once
    setToken("");
    onAsked();
  };

  const ready = typeof me === "object";
  const closed = me === "offline" || (ready && !me.open);
  const used = ready && me.left === 0;
  return (
    <section className="builder" data-author={model}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          build();
        }}
      >
        <fieldset disabled={busy || closed || used}>
          <div className="model-pick" role="group" aria-label="Which model writes it">
            {MODELS.map((id) => (
              <button key={id} type="button" data-author={id} aria-pressed={model === id} onClick={() => setModel(id)}>
                {authorName(id)}
              </button>
            ))}
          </div>
          <label htmlFor="idea">How should it play?</label>
          <textarea
            id="idea"
            rows={3}
            maxLength={500}
            value={idea}
            placeholder="Leave it empty, and the model comes up with its own strategy."
            onChange={(event) => setIdea(event.target.value)}
          />
          <div className="ideas">
            {IDEAS.map((text) => (
              <button key={text} type="button" onClick={() => setIdea(text)}>
                {text}
              </button>
            ))}
          </div>
          <label htmlFor="name">Its name</label>
          <input id="name" maxLength={20} value={name} placeholder={`Bot ${count + 1}`} onChange={(event) => setName(event.target.value)} />
        </fieldset>
        {ready && !closed && !used && <Turnstile ref={check} sitekey={me.sitekey} onToken={setToken} />}
        <div className="builder-go">
          <button type="submit" className="call" disabled={busy || closed || used || !token}>
            {busy ? "Building" : "Build my bot"}
          </button>
          <p role="status">
            {me === "asking" && "One moment"}
            {closed && (me === "offline" ? "New bots can't be made here right now, but you can still play matches below." : "Today's budget for new bots is used up. Come back tomorrow, or play matches below.")}
            {!closed && used && "You have used all of your bots. You can still let them fight."}
            {ready && !closed && !used && `${me.left} of ${me.limit} bots left`}
          </p>
        </div>
        {error && (
          <p className="builder-error" role="alert">
            {error}
          </p>
        )}
      </form>

      <div className="workshop" data-busy={busy}>
        <ol ref={progress as React.RefObject<HTMLOListElement>} aria-live="polite">
          {steps.map((step, i) => (
            <li key={i} data-state={step.state}>
              {step.text}
            </li>
          ))}
        </ol>
        <pre ref={paper} aria-label="What the model writes" tabIndex={0} />
        {steps.length === 0 && <p className="workshop-empty">Your bot&apos;s code will appear here while the model writes it.</p>}
      </div>
    </section>
  );
}
