# Bot Arena — Build Roadmap

> LLM agents write bots for a game you design, the bots fight in a sandbox, and each agent studies its losses and rewrites its bot. A tournament ranks everything, and a web UI shows replays, ratings and how each bot's strategy changed over time.

This roadmap is built for **learning**: every phase has a "what you'll learn" list, a "done when" checklist, and a git tag, so your GitHub history tells the story of the build.

---

## The key cost insight (read this first)

**The LLM never plays the game.** It only *writes code*. Matches are plain Python running on a CPU, which is free and fast. You pay for an LLM call only when an agent writes or revises a bot.

Rough budget: one revision ≈ 5–8k input tokens + 2–4k output tokens. On a cheap model that's on the order of **$0.005–0.02 per revision**, so **$20 ≈ 1,000+ bot revisions**. Check the current per-model prices on the [OpenCode Zen docs](https://opencode.ai/docs/en/zen) before you trust that number.

Other ways to keep costs down:
- Develop against **Zen's free models** and a **fake LLM** that returns canned code (for tests). Spend paid credits only on real tournament "seasons."
- Run tournaments as **batch seasons** (e.g. once a day), not 24/7.
- Make the frontend a **static site** that reads JSON results, so hosting costs $0.

---

## Architecture

```
                 ┌──────────────────────────┐
                 │  LLM agents (OpenCode    │  OpenAI-compatible API
                 │  Zen, cheap models)      │  https://opencode.ai/zen/v1
                 └────────────┬─────────────┘
                              │ writes / revises bot code
                              ▼
┌──────────┐   ┌──────────────────────────┐   ┌───────────────┐
│  Game    │◄──│  Match runner + sandbox  │──►│  Tournament   │
│  engine  │   │  (Docker, no network)    │   │  + ratings    │
│ (pure,   │   └────────────┬─────────────┘   │  (SQLite)     │
│ seeded)  │                │ replays (JSON)  └──────┬────────┘
└──────────┘                ▼                        │ results (JSON)
                 ┌──────────────────────────┐        │
                 │  Static data export      │◄───────┘
                 └────────────┬─────────────┘
                              ▼
                 ┌──────────────────────────┐
                 │  Next.js frontend        │  Cloudflare Pages / Vercel (free)
                 │  replay viewer, ladder,  │
                 │  bot family tree, charts │
                 └──────────────────────────┘
```

**Stack**
| Layer | Choice | Why |
|---|---|---|
| Engine, runner, agents | Python 3.12 + `uv` | Python is the default language for GenAI jobs |
| Sandbox | Docker (`--network none`, CPU/memory limits, read-only filesystem) | Real isolation for untrusted, AI-written code |
| Database | SQLite → Neon Postgres later if needed | Zero setup, free |
| LLM | OpenAI Python SDK pointed at the Zen base URL | One client, swap models easily |
| Frontend | Next.js + TypeScript + Tailwind + Canvas/PixiJS + Recharts | Looks good, widely used |
| Hosting | GitHub Actions (batch runs) + Cloudflare Pages (site) | Free for public repos |
| Optional live server | Oracle Cloud Always Free ARM VM | The only real always-on free VM |

**Windows note:** develop inside **WSL2 (Ubuntu)**. Docker Desktop needs it anyway, and process resource limits are Linux-only.

---

## Repo layout (monorepo)

```
bot-arena/
├── src/arena/         # one Python package (uv project at repo root)
│   ├── engine/        # game rules: pure, deterministic
│   ├── runner/        # sandbox + match runner
│   ├── tournament/    # scheduling, ratings, database
│   └── agents/        # LLM agent loop, prompts, cost tracking
├── tests/             # pytest tests
├── bots/              # handwritten baseline bots
├── web/               # Next.js frontend (Phase 7)
├── scripts/           # export results to static JSON, run a season
├── docs/              # GAME_RULES.md, BOT_API.md, decisions/ (ADRs)
└── .github/workflows/
```

---

## Phase 0 — Setup (2–3 days) · tag `v0.0`

**Build**
- A GitHub repo with a good README stub, an MIT license and a `.gitignore`.
- WSL2 + Docker Desktop + `uv` + Node 20.
- Python tooling: `ruff` (linter), `pytest`, `pre-commit`.
- GitHub Actions CI: lint + tests on every push.

**Learn:** monorepo structure, CI basics, keeping secrets out of git (`.env` in `.gitignore` from day one).

**Done when:** a pushed commit shows a green CI check.

---

## Phase 1 — Design the game and build the engine (1 week) · tag `v0.1`

Design an **original**, simple game where strategy matters. Example starting point (change it freely):

> **Territory.** A 2-player 24×24 grid. Each player starts with 3 units. Each turn, both players submit moves at the same time (N/S/E/W/stay) for each unit. A unit paints the cell it enters. Energy cells spawn from a seeded RNG, and collecting one lets you build a new unit. Two units moving into the same cell bounce back. After 300 turns, the player with more painted cells wins.

Why this shape: simultaneous moves (no first-move advantage), hidden trade-offs (expand vs. build units vs. block), and easy to draw.

**Build**
- `engine.step(state, actions) -> state`, a **pure function** with no I/O and no global state.
- A seeded RNG, so the same seed + same moves always produces the same game.
- A replay format: the initial state + list of actions per turn (small JSON that the frontend can play back).
- Two handwritten bots: `random_bot` and `greedy_bot`.
- A CLI: `arena match bots/greedy.py bots/random.py --seed 42`.
- `docs/GAME_RULES.md`, written so an LLM can understand it (it becomes part of your prompt later).

**Learn:** state machines, determinism, immutable data, property-based testing with `hypothesis` (e.g. "painted cells never exceed the grid size", "replaying a replay produces the same final state").

**Done when:** greedy beats random more than 90% of the time over 200 seeds, and the replay test passes.

---

## Phase 2 — Bot protocol + sandbox (1 week) · tag `v0.2`

Bots run as **separate processes** and talk to the runner over stdin/stdout, one JSON line per turn. This is the standard design for bot competition platforms.

**Build**
- `docs/BOT_API.md`: what the bot receives each turn (its view of the state) and what it must print (its moves).
- A runner that starts each bot in a Docker container:
  `--network none --memory 128m --cpus 0.5 --pids-limit 64 --read-only --user nobody`
- A time limit per turn (e.g. 100 ms) and a total time budget. An invalid move or a crash means the bot "stays" that turn. Too many failures and it forfeits.
- **Write evil bots to test the sandbox:** an infinite loop, a fork bomb, a bot that writes to disk, one that tries the network, one that allocates 2 GB, one that prints garbage. Each one should fail safely.

**Learn:** processes and pipes, timeouts, Linux isolation (namespaces, cgroups), thinking like an attacker. This is the phase interviewers ask about most.

**Done when:** all evil bots are contained, and a normal match runs in about 2 s or less.

---

## Phase 3 — Tournament + ratings (1 week) · tag `v0.3`

**Build**
- A SQLite schema: `bots`, `bot_versions` (code, parent version, author agent, reasoning), `matches`, `ratings`.
- A scheduler: round-robin for small pools, Swiss pairing for larger ones.
- Ratings with `openskill` (a free TrueSkill-style library), so you get a rating *and* an uncertainty.
- Parallel matches with `concurrent.futures` / asyncio, capped by CPU count.
- CLI: `arena season run --matches 500`.

**Learn:** database schema design, concurrency, statistics (why one win proves nothing; confidence intervals).

**Done when:** a season with 10 bots produces a stable leaderboard, and re-running it gives a similar ranking.

---

## Phase 4 — First LLM agent: write a bot (1 week) · tag `v0.4`

**Build**
- An LLM client: the `openai` SDK with `base_url="https://opencode.ai/zen/v1"` and the key from the env var `OPENCODE_API_KEY`. Put it behind your own small interface so you can swap in the fake LLM for tests.
- The agent prompt: GAME_RULES.md + BOT_API.md + a starter template → "write a bot."
- A validation loop (your first real agent loop):
  1. Extract the code → 2. syntax/lint check → 3. smoke match vs. `random_bot` → 4. if anything fails, send the error back to the LLM and retry (max 3 times).
- **Cost tracking from day one:** log every call (model, input/output tokens, $, latency, success) to a `llm_calls` table. Add a **hard budget cap**: refuse to call when today's spend passes $X.

**Learn:** prompt design, structured output, retry loops with error feedback, cost engineering.

**Done when:** you run 3 different cheap models, each produces a working bot, and you know the $ cost of each.

---

## Phase 5 — The self-improvement loop (1.5–2 weeks) · tag `v0.5` ⭐ the core of the project

**Build**
- A **replay summarizer**: don't send raw replays to the LLM (too many tokens). Compute stats in Python, e.g. "you lost territory in the top-left between turns 80–140; your units collided with each other 37 times; the opponent built 4 units by turn 60, you built 1." This is a big cost and quality win.
- The revision step: the agent gets its current code + the loss summaries + its own previous notes. It writes a **hypothesis** ("I'm losing because I expand too slowly early") before changing the code. Store that reasoning with the version.
- A **promotion gate** (like CI for strategies): a new version is promoted only if it beats its parent over N seeds with statistical significance. Otherwise it's discarded, but kept in the history.
- **Population:** 4–8 agents, each with a different model and/or "personality" (aggressive, defensive, economic) to keep strategies diverse.
- A **hall of fame:** new versions must also beat a pool of old champions. This stops strategies from going in circles (rock-paper-scissors cycling).

**Learn:** agent architecture, writing evals for your agent, overfitting vs. generalization, multi-agent dynamics.

**Done when:** over a 20-generation run, the best bot's rating clearly climbs, and you can point to a specific strategy the agents invented.

---

## Phase 6 — Observability + experiments (4–5 days) · tag `v0.6`

**Build**
- A trace for each revision: prompt → response → validation result → match results → promoted or not.
- Experiments that become your README's results section:
  - **Rating gained per dollar, by model** (the headline chart).
  - How often code fails to compile or loses the smoke match, by model.
  - Replay summaries vs. no summaries: does the extra context help?
  - Does the hall of fame reduce strategy cycling?

**Learn:** experiment design, honest reporting (write up what *didn't* work too).

**Done when:** you have 3–4 charts and a written conclusion for each.

---

## Phase 7 — Frontend (1.5–2 weeks) · tag `v0.7`

Build it as a **static site** that reads JSON files exported by `scripts/export.py`.

**Pages**
1. **Ladder:** a leaderboard with rating ± uncertainty, model, generation, and win-rate sparklines.
2. **Replay viewer** (the eye-catcher): a Canvas or PixiJS grid animation with play/pause, a scrubber, speed control, and a click-to-follow-a-unit option.
3. **Bot family tree:** a version tree per agent. Click a node to see the code diff from its parent and the agent's hypothesis ("why I changed this").
4. **Experiments:** the charts from Phase 6.
5. **About / how it works:** an architecture diagram.

**Learn:** React + TypeScript, canvas animation loops (`requestAnimationFrame`), data visualization, designing a UI around a story.

**Done when:** someone who has never seen the project understands it from the homepage in 30 seconds.

---

## Phase 8 — Deploy for free (3–4 days) · tag `v1.0` 🚀

**Build**
- A GitHub Actions workflow on a **cron schedule** (e.g. daily) that runs a season: N agent revisions + the tournament, with a strict budget cap. It stores the `OPENCODE_API_KEY` in GitHub Secrets.
- Export results to JSON → upload to **Cloudflare R2** (free tier) or commit them to a `data` branch.
- Deploy the frontend on **Cloudflare Pages** or **Vercel**. It rebuilds automatically when the data changes.
- A polished README: GIF of the replay viewer, architecture diagram, results charts, "what I learned," and a cost breakdown.

**Learn:** CI/CD, secrets management, scheduled jobs, static-first architecture.

**Hosting cost: $0.** Hosted GitHub Actions runners are free for public repos. Check the current GitHub pricing page, since terms change.

---

## Phase 9 — Stretch goals (pick any)

- **Live mode:** an Oracle Always Free VM running FastAPI + WebSockets that streams matches as they're played.
- **Humans vs. agents:** let visitors upload their own bot and see where it ranks. Your Phase 2 sandbox is what makes this safe.
- **A second game** to test whether the agent loop works on any game.
- **A write-up:** a blog post or short paper, e.g. "What 1,000 LLM-written bots taught me about self-improving agents."

---

## How to actually learn from this (not just ship it)

1. **Write each phase's core code yourself.** Use AI as a tutor and reviewer: ask it to explain, critique and suggest tests, not to write the whole phase.
2. **Write the tests before or alongside the code**, especially the engine and the sandbox.
3. **Keep `docs/decisions/`.** For every non-obvious choice, write a short note: "We chose X over Y because…". These notes become your interview answers.
4. **Commit small, tag each phase,** and write a short "what I learned" note in each GitHub release.
5. **Post progress** (LinkedIn or a blog) at v0.2, v0.5 and v1.0. Recruiters notice projects built in public.

## Rough timeline

| Weeks | Phases |
|---|---|
| 1 | 0, 1 |
| 2 | 2 |
| 3 | 3, 4 |
| 4–5 | 5 |
| 6 | 6 |
| 7–8 | 7 |
| 9 | 8 → **v1.0 live** |

## References
- OpenCode Zen docs (OpenAI-compatible endpoint, pay-as-you-go, some free models): https://opencode.ai/docs/en/zen
- Free hosting tiers compared (Sept 2026): https://flaviocopes.com/hosting-free-tiers/
- Inspiration for iterative tournament evaluation: CATArena — https://arxiv.org/html/2510.26852v1
