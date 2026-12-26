# Bot Arena

**AI models write bots, the bots fight, and the models study how they lost to write better ones.**

### [▶ Watch, play and build your own bot at botarena.eshans.me](https://botarena.eshans.me)

[![A match between two bots written by GPT 6 Luna. Orange wins after being 348 cells behind](docs/match.webp)](https://botarena.eshans.me/replays/2750/)

*A real match between two bots, both written by GPT 6 Luna. Orange was 348 cells behind and still won.*

## What it does

The LLMs build bots for the game [Territory](docs/GAME_RULES.md): two armies paint a 24×24 grid, and whoever holds more
of it after 300 turns wins. The models never play it themselves. They write a program that does,
and then they improve it:

```mermaid
flowchart LR
    write["Model writes a bot"] --> test["Test matches<br/>in a sandbox"]
    test -- "it fails: here is why" --> write
    test -- "it works" --> season["Season<br/>against other bots"]
    season --> report["Report on<br/>lost matches"]
    report --> rewrite["Model says why it loses<br/>and rewrites the bot"]
    rewrite --> gate{"Clearly better in<br/>100 matches?"}
    gate -- "yes: keep it" --> season
    gate -- "no: remember what failed" --> report
```

## Does it work?

Yes. In a controlled experiment, six bots went through five generations of this loop. An exam
against three opponents they had **never met** compared their first and last versions:

| | Exam games won, of 720 |
|---|---|
| First versions | 238 |
| After five generations | **459** |

- **All six bots got clearly stronger.** Fewer than half of the rewrites were good enough to be
  kept: 13 of 28.
- **It's cheap.** Writing a bot costs about $0.001, and the whole run cost under 6 cents.
- **Not everything helped.** A stricter test for new versions made no clear difference, and whether
  the loss reports help is still open. With six bots per run, only large effects can be seen.

All experiments, including what didn't work: [docs/RESULTS.md](docs/RESULTS.md).

## How it's built

```mermaid
flowchart TB
    subgraph laptop["Laptop: the arena (Python)"]
        agents["Agents: write, study, rewrite"] --> pool["Matches in parallel"]
        pool --> box["Docker sandbox, one per bot"]
        pool --> db[("SQLite: matches, replays,<br/>versions, traces, costs")]
        db --> agents
    end
    subgraph browser["Visitor's browser"]
        site["Website (Next.js)"] --> py["The same Python engine,<br/>in its own thread"]
    end
    subgraph cloud["Cloudflare, free plan"]
        files["Static files"]
        worker["Worker: limits, budget, API key"] --> d1[("D1: counters")]
    end
    models["Small models: Claude Haiku 5.5, GPT 6 Luna<br/>and, for visitors, Qwen and GLM"]
    db -- "exported once" --> files --> site
    site -- "build or improve a bot" --> worker --> models
    agents --> models
```

Some parts that were interesting to build:

- **Running code nobody has checked.** Every bot runs in a Docker container without network, root
  or a writable disk, with limits on time and memory. Eleven [malicious bots](bots/evil) try to
  break out in every test run. → [docs/SANDBOX.md](docs/SANDBOX.md)
- **Telling progress from luck.** A new version has to win a statistical test, is checked against
  the rest of the field, and is finally judged by opponents it has never met.
  → [gate.py](src/arena/tournament/gate.py), [exam.py](src/arena/tournament/exam.py)
- **Reports a model can use.** A replay is about 50,000 tokens. A report says in a page why units got stuck,
  where they were, and when the match was lost. → [study.py](src/arena/agents/study.py)
- **Matches without a server.** The Python engine runs unchanged in the browser through
  WebAssembly, so visitors can play as many matches as they like for free.
  → [worker.js](web/public/arena/worker.js)
- **A public button that costs money.** Every request to a model is paid for out of a fixed daily
  budget, reserved in one database statement, so it holds even when many requests arrive at once.
  → [limits.ts](server/src/limits.ts)
- **Updates that undo themselves.** Every merge goes online after all tests have passed. If the
  live site then fails its check, the version before comes back. → [release.sh](scripts/release.sh)

## Try it

The quickest way is [the website](https://botarena.eshans.me/play/). To run matches on your own
computer you need [uv](https://docs.astral.sh/uv/) and Docker:

```bash
uv sync
uv run arena match bots/greedy_bot.py bots/random_bot.py
uv run arena season bots/*.py --matches 90
uv run arena leaderboard
```

You can [write a bot by hand](docs/BOT_API.md) too: it's one Python function. The best of the ten
hand-written ones, `collector_bot`, still beats every bot the models have written.
Everything else, from evolving bots to running the website: [docs/RUNNING.md](docs/RUNNING.md).
