import { botName } from "@/lib/names";
import { type Experiments, RUNS, type RunName } from "@/lib/types";
import { Reveal } from "./Reveal";

/** What became of every rewrite: one square for each bot and generation. */
export function KeptGrid({ runs }: { runs: Experiments }) {
  return (
    <Reveal className="kept">
      {(Object.keys(RUNS) as RunName[]).map((run) => {
        const all = runs[run].flatMap((result) => result.generations);
        const kept = all.filter((what) => what === "kept").length;
        const tested = kept + all.filter((what) => what === "rejected").length;
        return (
          <section key={run}>
            <h3>{RUNS[run].title}</h3>
            <p>
              {kept} of {tested} kept
            </p>
            {runs[run].map((result) => (
              <div key={result.bot} className="kept-row" data-author={result.model}>
                <span>{botName(result.bot)}</span>
                {result.generations.map((what, i) => (
                  <i
                    key={i}
                    data-what={what}
                    role="img"
                    aria-label={`Generation ${i + 1}: ${what}`}
                    style={{ transitionDelay: `${200 + i * 140}ms` }}
                  />
                ))}
              </div>
            ))}
          </section>
        );
      })}
    </Reveal>
  );
}
