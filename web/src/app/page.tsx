import Link from "next/link";
import { CountUp } from "@/components/CountUp";
import { Loop } from "@/components/Loop";
import { PaintField } from "@/components/PaintField";
import { Reveal } from "@/components/Reveal";
import { ScrollMatch } from "@/components/ScrollMatch";
import { getBots, getExperiments, getReplays, getSite } from "@/lib/data";
import { LINKS } from "@/lib/links";
import { botName } from "@/lib/names";

const PITCH =
  "Claude and GPT write programs that play a game of territory. Then they read how they lost, rewrite their own code, and go again. A new version only survives if a hundred matches prove that it's better.";

const INSIDE = [
  [
    "Untrusted code stays locked in",
    "Every bot runs in its own container, with no network, no special rights, and hard limits on time and memory. Eleven malicious bots try to break out in the tests.",
  ],
  [
    "The agents check their own work",
    "A model's reply is validated, played in test matches, and sent back with the exact error if it fails. Every prompt, reply and cent is on record.",
  ],
  [
    "Same seed, same match",
    "The engine is deterministic, so any replay can be played again and verified. When both sides make mirrored moves, the match must end in an exact draw.",
  ],
  [
    "Statistics before claims",
    "Ratings come with their uncertainty, new versions have to rule out luck, and progress is measured against opponents the bots never met.",
  ],
];

export default function Home() {
  const site = getSite();
  const replays = getReplays();
  const byModels = replays.filter((r) => r.players.every((p) => p.author !== "human"));
  const comeback = byModels.find((r) => r.kind === "comeback") ?? replays[0];
  // The example in the loop: the kept rewrite that beat its old version most clearly.
  const [bot, version] = getBots()
    .flatMap((b) => b.versions.map((v) => [b, v] as const))
    .filter(([b, v]) => v.parent === 1 && v.verdict?.accepted && b.author.startsWith("claude"))
    .sort((x, y) => (y[1].verdict?.wins ?? 0) - (x[1].verdict?.wins ?? 0))[0];
  const exam = getExperiments().control;
  const total = (key: "before" | "after" | "games") => exam.reduce((sum, result) => sum + result[key], 0);

  return (
    <>
      <section className="hero">
        <PaintField />
        <div>
          <h1>
            AI writes the bots.
            <br />
            The bots fight.
          </h1>
          <div className="hero-lead">
            <p>Language models that learn from their losses and rewrite their own code.</p>
            <Link href="/play/" className="call">
              Build your own bot
            </Link>
            <Link href={`/replays/${comeback.id}/`} className="call quiet">
              Watch a match
            </Link>
            {LINKS.map((link) => (
              <a key={link.name} href={link.href} className="call quiet">
                {link.name}
              </a>
            ))}
          </div>
        </div>
        <p className="hero-hint">Move to paint for orange. Click for a wave.</p>
      </section>

      <section className="lead-in">
        <p>
          {PITCH.split(" ").map((word, i) => (
            <span key={i} style={{ "--i": i } as React.CSSProperties}>
              {word}{" "}
            </span>
          ))}
        </p>
      </section>

      <ScrollMatch info={comeback} />

      <section className="band">
        <Reveal>
          <h2 className="big">Lose, learn, repeat</h2>
        </Reveal>
        <Loop version={version} bot={botName(bot.bot)} />
      </section>

      <section className="band proof">
        <Reveal>
          <h2 className="big">Does it work?</h2>
          <p>
            Six bots improved for five generations. Then they faced three opponents they had never met. All six had
            become clearly stronger.
          </p>
          <div className="proof-bars">
            {(["before", "after"] as const).map((key) => (
              <div key={key} data-key={key} style={{ "--fill": total(key) / total("games") } as React.CSSProperties}>
                <i aria-hidden="true" />
                <b>
                  <CountUp value={total(key)} />
                </b>
                <span>{key === "before" ? "games won by their first versions" : `by their last ones, out of ${total("games")}`}</span>
              </div>
            ))}
          </div>
          <Link href="/experiments/" className="call">
            See the experiments
          </Link>
        </Reveal>
      </section>

      <section className="band numbers">
        <Reveal>
          <p>
            <b>
              <CountUp value={site.matches} />
            </b>
            matches on record
          </p>
        </Reveal>
        <Reveal delay={80}>
          <p>
            <b>
              <CountUp value={site.rewrites} />
            </b>
            times a model rewrote its bot
          </p>
        </Reveal>
        <Reveal delay={160}>
          <p>
            <b>
              <CountUp value={site.kept} />
            </b>
            rewrites that proved better
          </p>
        </Reveal>
        <Reveal delay={240}>
          <p>
            <b>
              <CountUp value={site.cost} decimals={2} prefix="$" />
            </b>
            known cost of all AI requests
          </p>
        </Reveal>
      </section>

      <section className="band inside">
        <Reveal>
          <h2 className="big">Under the hood</h2>
        </Reveal>
        <ul>
          {INSIDE.map(([title, text]) => (
            <li key={title}>
              <Reveal>
                <h3>{title}</h3>
                <p>{text}</p>
              </Reveal>
            </li>
          ))}
        </ul>
        <p className="tools">Python, Docker, SQLite, Pydantic, OpenSkill, TypeScript, React and Next.js</p>
      </section>

      <nav className="doors" aria-label="Explore">
        <Link href="/replays/">
          <span>Watch the matches</span>
        </Link>
        <Link href="/leaderboard/">
          <span>See who leads</span>
        </Link>
        <Link href="/evolution/">
          <span>Read their minds</span>
        </Link>
      </nav>
    </>
  );
}
