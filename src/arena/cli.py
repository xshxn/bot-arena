"""Command-line interface.

arena match bots/random_bot.py bots/random_bot.py --seed 42
arena match bots/a.py bots/b.py --out data/replays/a_vs_b.json
arena verify data/replays/a_vs_b.json
arena bench bots/greedy_bot.py bots/random_bot.py --seeds 50

Bots run in Docker containers. Add --no-sandbox to run them directly in this process:
faster, but only for code you trust.
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
import time
from pathlib import Path

from arena import replay
from arena.engine.state import GameConfig
from arena.match import Bot, benchmark, load_bot, run_match
from arena.runner.errors import SandboxError
from arena.runner.sandbox import SandboxedBot


def open_bots(args: argparse.Namespace) -> tuple[Bot, Bot]:
    load = SandboxedBot.from_file if args.sandbox else load_bot
    return load(args.bot_a), load(args.bot_b)


def cmd_match(args: argparse.Namespace) -> int:
    bots = open_bots(args)
    names = (Path(args.bot_a).stem, Path(args.bot_b).stem)
    config = GameConfig()
    if args.max_turns:
        config = dataclasses.replace(config, max_turns=args.max_turns)

    out = run_match(bots, names=names, seed=args.seed, config=config)
    s0, s1 = out.result.scores
    w = out.result.winner
    winner = "draw" if w is None else f"player {w} ({names[w]})"
    print(f"player 0 ({names[0]}) {s0} - {s1} player 1 ({names[1]})   winner: {winner}")
    for player in (0, 1):
        if out.errors[player]:
            forfeited = "FORFEITED, " if player in out.result.forfeits else ""
            print(
                f"  player {player} ({names[player]}): {forfeited}"
                f"{out.errors[player]} failed turns, last: {out.last_error[player]}"
            )

    if args.out:
        replay.save(out.replay, Path(args.out))
        print(f"replay saved to {args.out}")
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    bot_a, bot_b = open_bots(args)
    name_a, name_b = Path(args.bot_a).stem, Path(args.bot_b).stem
    seeds = range(args.start_seed, args.start_seed + args.seeds)
    started = time.perf_counter()
    r = benchmark(bot_a, bot_b, seeds)
    elapsed = time.perf_counter() - started
    print(f"{name_a} vs {name_b}: {r.games} games ({args.seeds} seeds x both sides)")
    print(f"  wins {r.wins}  draws {r.draws}  losses {r.losses}  ->  win rate {r.win_rate:.1%}")
    if r.errors:
        print(f"  {name_a}: {r.errors} failed turns, {r.forfeits} forfeits, last: {r.last_error}")
    print(f"  {elapsed:.1f}s ({elapsed / r.games:.2f}s per game)")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    ok = replay.verify_replay(replay.load(Path(args.replay)))
    print("replay OK" if ok else "replay does NOT match the engine")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="arena", description="Territory bot arena")
    sub = parser.add_subparsers(dest="command", required=True)

    m = sub.add_parser("match", help="play one match between two bot files")
    m.add_argument("bot_a", help="path to player 0's bot file")
    m.add_argument("bot_b", help="path to player 1's bot file")
    m.add_argument("--seed", type=int, default=0)
    m.add_argument("--max-turns", type=int, default=None)
    m.add_argument("--out", help="where to save the replay JSON")
    m.set_defaults(func=cmd_match)

    b = sub.add_parser("bench", help="win rate of bot A vs bot B over many seeds")
    b.add_argument("bot_a")
    b.add_argument("bot_b")
    b.add_argument("--seeds", type=int, default=50, help="number of seeds (2 games each)")
    b.add_argument("--start-seed", type=int, default=0)
    b.set_defaults(func=cmd_bench)

    for command in (m, b):
        command.add_argument(
            "--no-sandbox",
            dest="sandbox",
            action="store_false",
            help="run the bots in this process (faster; TRUSTED bots only)",
        )

    v = sub.add_parser("verify", help="re-simulate a replay and check it is genuine")
    v.add_argument("replay")
    v.set_defaults(func=cmd_verify)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except SandboxError as error:
        print(f"sandbox error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
