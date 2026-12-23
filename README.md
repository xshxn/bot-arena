# Bot Arena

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
- [ ] Phase 4+ — LLM agents that write and improve bots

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
uv run pytest
```
