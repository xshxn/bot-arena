# Running it yourself

## The arena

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

## The website

The website is in [web](../web). It needs Node.js:

```bash
uv run python scripts/export.py data/arena.db web/public/data  # only to update its data
uv run python scripts/bundle.py  # after changing the engine, a bot or the prompt
cd web && npm install && npm run dev
```

Visitors can also have bots written. That needs the small server in [server](../server), which keeps
the API key and enforces the limits: 6 bots per visitor, 3 improvements per bot, 20 bots a day per
internet connection, and $0.25 a day in total. Matches need no server. The same Python engine runs
in the browser, in its own thread without network access
([how that is contained](SANDBOX.md#in-a-visitors-browser)).
To run everything on your own computer:

```bash
(cd web && npm install && npm run build)
cd server && npm install
set -a; . ../.env; set +a  # the API key
export COOKIE_KEY=local TURNSTILE_SECRET=1x0000000000000000000000000000000AA  # a public test key
npm run dev  # http://localhost:3113
```

It runs on Cloudflare's free plan: one Worker, a D1 database and Turnstile, all described in
[cloudflare.config.ts](../server/cloudflare.config.ts).

## Going online

Every merge into `main` goes online by itself, once all tests have passed. Then
[release.sh](../scripts/release.sh) checks the live site and goes back to the version before if
something doesn't work. To do the same by hand, run `npx cf auth login` once and then
`npm run deploy`, both in `server/`.

The three secrets (`OPENCODE_API_KEY`, `TURNSTILE_SECRET`, `COOKIE_KEY`) are stored at Cloudflare
and stay there between versions. Three commands in `server/` look after the live site:

```bash
npm run status    # bots, money and broken-off answers of the last seven days
npm run bots:off  # no new bots from this second on; matches still work
npm run bots:on
```
