import type { Metadata } from "next";
import { CostPlot } from "@/components/CostPlot";
import { ExamChart } from "@/components/ExamChart";
import { KeptGrid } from "@/components/KeptGrid";
import { LuckTest } from "@/components/LuckTest";
import { Reveal } from "@/components/Reveal";
import { getExperiments } from "@/lib/data";

export const metadata: Metadata = {
  title: "Experiments",
  description: "Do the bots really get stronger, and what makes them improve? Three runs, one change at a time.",
};

export default function Experiments() {
  const runs = getExperiments();
  return (
    <div className="page experiments">
      <h1>Experiments</h1>
      <p className="intro">
        Do the bots really get stronger, and what helps them? Six bots improved for five generations, three times over
        from the same start. Only one thing changed each time.
      </p>

      <section>
        <Reveal>
          <h2>They really get stronger</h2>
          <p>
            Three hand-written bots were kept away from the whole run. At the end, the first and last version of each bot
            played 120 games against them, on the same maps. In runs A and B all six bots clearly improved; in run C, four
            did.
          </p>
        </Reveal>
        <ExamChart runs={runs} />
      </section>

      <section>
        <Reveal>
          <h2>Is the difference real?</h2>
          <p>
            B won more games than A, and C won fewer. But if two runs were equally good, each bot&apos;s result could just
            as well have gone the other way. Click a bot to turn its result around, and watch where the total lands.
          </p>
        </Reveal>
        <LuckTest runs={runs} />
        <p className="caveat">
          Each run counts as six observations, one per bot, however many games it played. So few can only show large
          effects: &ldquo;no clear difference&rdquo; doesn&apos;t mean there is none.
        </p>
      </section>

      <section>
        <Reveal>
          <h2>Most rewrites fail</h2>
          <p>
            A colored square is a rewrite that was kept, a dark one was rejected. A missing square means the bot lost no
            matches, so there was nothing to learn. Without loss reports, about half as many were kept as in run A.
          </p>
        </Reveal>
        <KeptGrid runs={runs} />
      </section>

      <section>
        <Reveal>
          <h2>A cent goes a long way</h2>
          <p>
            Both models improved their bots by about the same amount, but Luna&apos;s rewrites cost a third less. All
            three runs together cost 16 cents.
          </p>
        </Reveal>
        <CostPlot runs={runs} />
      </section>
    </div>
  );
}
