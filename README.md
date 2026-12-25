# Bot Arena

**[botarena.eshans.me](https://botarena.eshans.me)**: watch matches, or have a model write a bot for you.

LLM agents write bots for a strategy game, the bots fight in a sandbox, and the
agents study their losses to rewrite better bots.


## The game: Territory

Two players move units around a 24×24 grid at the same time. Every cell a unit stands on gets
painted its color; collecting energy lets you build more units. After 300 turns, whoever has
painted more cells wins. Full rules: [docs/GAME_RULES.md](docs/GAME_RULES.md).
How to write a bot: [docs/BOT_API.md](docs/BOT_API.md).
How untrusted bots are contained: [docs/SANDBOX.md](docs/SANDBOX.md).

## Status

- [x] **Phase 0** — tooling, CI
- [x] **Phase 1** — deterministic game engine, bot protocol, verifiable replays, baseline bots
- [x] **Phase 2** — every bot runs in a locked-down Docker container, tested with [deliberately malicious bots](bots/evil)
- [x] Tournaments — matches run in parallel, every result and replay is saved, bots get skill ratings
- [x] LLM agents that write a bot, test it in the sandbox and fix their own mistakes
- [x] LLM agents that study their losses and improve their bots
- [x] Controlled experiments on what makes them improve, judged by opponents they never met
- [x] A website where visitors watch matches, have a model write a bot for them, let it fight in their browser, and have it improved after a loss

### Bots that improve themselves

Two bots from each model went through ten generations. In each one, the model reads reports on its
bot's losses and its own earlier notes, says why it thinks the bot loses, and rewrites it. The new
version replaces the old one only if it wins significantly more than half of 100 matches between
them and does not do significantly worse against the other bots. 11 of 40 rewrites passed. The
whole run took 3.5 hours on a laptop and cost $0.08.

![Rating of each bot by generation](docs/evolution.svg)

Every rating went up, but a rating also rises when a bot gets better at beating its own relatives.
So the first and last versions also played 120 games each on new maps against the four strongest
hand-written bots, which never change and whose code the models never see:

| Bot | Games won, first version | Last version | Verdict |
|---|---|---|---|
| `claude-haiku-5-5-1` | 39 of 120 | 74 | stronger |
| `claude-haiku-5-5-2` | 50 | 81 | stronger |
| `gpt-6-luna-1` | 70 | 75 | no clear change (p = 0.42) |
| `gpt-6-luna-2` | 66 | 50 | probably weaker (p = 0.01) |

So self-improvement worked for the two bots that started out weakest. The other two gained rating
without getting better against these four: small losses against other bots can slip through the
test and add up. No version caught up with `collector_bot`. With two bots per model, this doesn't
show that one model is better at improving than the other.

### What makes them improve?

The same six bots, three from each model, went through five generations three times. Only one
thing changed between the runs:

- **A: control.** The loop described above.
- **B: stricter test.** A new version must also be clearly better against bots that never change.
- **C: no loss reports.** The model sees only its results and scores, not why it lost.

Three hand-written bots were held out: the evolving bots never met them. At the end, the first and
last version of each bot played 120 games against them on the same maps.

![Exam games won by each bot before and after each run](docs/experiments/exam.svg)

- **Self-improvement generalizes.** In A and B, all six bots got clearly stronger against opponents
  they had never met. In C, four of six did.
- **The stricter test made no clear difference.** B won 28 more exam games than A out of 720, but
  only three of six bots did better (p = 0.50).
- **Whether loss reports help is still open.** Without them, 7 of 28 rewrites were kept instead of
  13, and the bots won 46 fewer exam games. But two of the six did better without reports, so this
  could easily be luck (p = 0.78).

The comparisons between runs count each bot as one observation, however many games it played. Six
bots can only show large effects, so "no clear difference" doesn't mean "no difference".

![Which rewrites were kept in each generation](docs/experiments/rewrites.svg)

![Exam games gained by each bot against the cost of its rewrites](docs/experiments/cost.svg)

- **Luna was cheaper for a similar gain:** 34 more exam games per bot for 0.69 cents, against 37
  for 1.04 cents with Haiku. All three runs together cost $0.16.
- **The code almost always worked.** Only 3 of the 87 replies failed: one had no complete code
  block, and two were bots that played worse than random. None crashed or timed out.

All numbers are in [results.json](docs/experiments/results.json).

### Bots written by LLMs

Claude Haiku 5.5 and GPT 6 Luna each wrote three bots from the rules and one example, the random
bot. Then they played a 480-match season against the ten hand-written bots below:

| Model | Places (of 16) | Average score | Matches won | Cost per bot |
|---|---|---|---|---|
| GPT 6 Luna | 2, 4, 9 | 24.1 | 126 of 180 | $0.0009 |
| Claude Haiku 5.5 | 6, 7, 10 | 16.3 | 96 of 180 | $0.0010 |

None of them had a failed turn, and none finished above `collector_bot`. Three bots per model is a
small sample, so this is a hint about the models, not proof.

### Baselines

Ten hand-written bots, each with a different strategy, after a 540-match season:

| # | Bot | Strategy | Score | Won |
|---|---|---|---|---|
| 1 | `collector_bot` | gathers energy until its army is full, then paints | 38.0 | 100 of 108 |
| 2 | `blocker_bot` | parks a unit on the enemy's home so it can't build | 32.2 | 89 |
| 3 | `greedy_bot` | takes the most valuable cell nearby | 27.9 | 80 |
| 4 | `spreader_bot` | gives each unit its own area | 24.8 | 73 |
| 5 | `raider_bot` | goes for enemy paint first | 16.2 | 52 |
| 6 | `defender_bot` | keeps its own half painted | 16.1 | 52 |
| 7 | `sweeper_bot` | sweeps rows like a lawnmower | 12.5 | 44 |
| 8 | `trio_bot` | never builds | 3.1 | 25 |
| 9 | `wanderer_bot` | walks straight, turns at random | 2.4 | 24 |
| 10 | `random_bot` | moves at random | -18.4 | 1 |

The score is a cautious skill estimate: skill minus three times the uncertainty. A second season
on different seeds gave the same ranking.

The engine is checked for fairness: when both players make mirror-image moves, every game
must end in a draw.

## Try it

Needs [uv](https://docs.astral.sh/uv/) and Docker.

```bash
uv sync
uv run arena match bots/greedy_bot.py bots/random_bot.py --seed 3 --out data/replays/demo.json
uv run arena verify data/replays/demo.json
uv run arena match bots/evil/infinite_loop.py bots/random_bot.py  # watch it forfeit
uv run arena bench bots/greedy_bot.py bots/random_bot.py --seeds 25 --no-sandbox  # faster
uv run arena season bots/*.py --matches 500  # every bot against every other
uv run arena leaderboard

# Have a model write a bot. Needs OPENCODE_API_KEY in .env; stops at $1 a day.
uv run --env-file .env arena write gpt-6-luna
uv run arena show gpt-6-luna-1
uv run arena trace gpt-6-luna-1  # every change, or @2 for how version 2 was made

# Let saved bots improve. Stop it whenever you like; `arena evolve` without names continues.
uv run --env-file .env arena evolve gpt-6-luna-1 claude-haiku-5-5-1 --generations 10 \
    --hold-out collector_bot spreader_bot
uv run arena exam  # did they get stronger against the bots that were held out?
uv run arena season bots/*.py gpt-6-luna-1

# Repeat the experiments. Takes about 8 hours; START.db needs a season with all these bots.
uv run --env-file .env python scripts/experiments.py START.db data/experiments
uv run python scripts/plot_experiments.py data/experiments docs/experiments

uv run pytest
```

The website is in [web](web). It needs Node.js:

```bash
uv run python scripts/export.py data/arena.db web/public/data  # only to update its data
uv run python scripts/bundle.py  # after changing the engine, a bot or the prompt
cd web && npm install && npm run dev
```

Visitors can also have bots written. That needs the small server in [server](server), which keeps
the API key and enforces the limits: 6 bots per visitor, 3 improvements per bot, 20 bots a day per
internet connection, and $0.25 a day in total. Matches need no server. The same Python engine runs
in the browser, in its own thread without network access
([how that is contained](docs/SANDBOX.md#in-a-visitors-browser)).
To run everything on your own computer:

```bash
(cd web && npm install && npm run build)
cd server && npm install
set -a; . ../.env; set +a  # the API key
export COOKIE_KEY=local TURNSTILE_SECRET=1x0000000000000000000000000000000AA  # a public test key
npm run dev  # http://localhost:3113
```

It runs on Cloudflare's free plan: one Worker, a D1 database and Turnstile, all described in
[cloudflare.config.ts](server/cloudflare.config.ts).

Every merge into `main` goes online by itself, once all tests have passed. Then
[release.sh](scripts/release.sh) checks the live site and goes back to the version before if
something doesn't work. To do the same by hand, run `npx cf auth login` once and then
`npm run deploy`, both in `server/`.

The three secrets (`OPENCODE_API_KEY`, `TURNSTILE_SECRET`, `COOKIE_KEY`) are stored at Cloudflare
and stay there between versions. Three commands in `server/` look after the live site:

```bash
npm run status    # bots, money and broken-off answers of the last seven days
npm run bots:off  # no new bots from this second on; matches still work
npm run bots:on
```
