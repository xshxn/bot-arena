# Bot Arena

LLM agents write bots for an original strategy game, the bots fight in a sandbox, and the
agents study their losses to rewrite better bots.

🚧 Work in progress.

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
- [ ] Phase 3 — tournaments and ratings
- [ ] Phase 4+ — LLM agents that write and improve bots

### Baselines

| Matchup | Win rate |
|---|---|
| `greedy_bot` vs `random_bot` | 100% (50 games) |
| `greedy_bot` vs `greedy_bot` | 50% |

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
uv run pytest
```
