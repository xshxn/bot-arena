import Link from "next/link";
import { CountUp } from "@/components/CountUp";
import { Loop } from "@/components/Loop";
import { PaintField } from "@/components/PaintField";
import { Reveal } from "@/components/Reveal";
import { ScrollMatch } from "@/components/ScrollMatch";
import { getBots, getReplays, getSite } from "@/lib/data";
import { botName } from "@/lib/names";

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

  return (
    <>
      <section className="hero">
        <PaintField />
        <h1>
          AI writes the bots.
          <br />
          The bots fight.
        </h1>
        <p className="hero-hint">Move to paint for orange. Click for a wave.</p>
      </section>

      <Reveal className="lead-in">
        <p>
          Language models write programs that play a game of territory. Then they read how they lost, rewrite their own
          code, and go again.
        </p>
      </Reveal>

      <ScrollMatch info={comeback} />

      <section className="band">
        <Reveal>
          <h2 className="big">Lose, learn, repeat</h2>
        </Reveal>
        <Loop version={version} bot={botName(bot.bot)} />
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
