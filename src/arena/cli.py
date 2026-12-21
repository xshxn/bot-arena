"""Command-line interface.

arena match bots/random_bot.py bots/random_bot.py --seed 42
arena match bots/a.py bots/b.py --out data/replays/a_vs_b.json
arena verify data/replays/a_vs_b.json
arena bench bots/greedy_bot.py bots/random_bot.py --seeds 50
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
import time
from pathlib import Path

from arena import replay
from arena.engine.state import GameConfig
from arena.match import benchmark, load_bot, run_match


def cmd_match(args: argparse.Namespace) -> int:
    bots = (load_bot(args.bot_a), load_bot(args.bot_b))
    names = (Path(args.bot_a).stem, Path(args.bot_b).stem)
    config = GameConfig()
    if args.max_turns:
        config = dataclasses.replace(config, max_turns=args.max_turns)

    out = run_match(bots, names=names, seed=args.seed, config=config)
    s0, s1 = out.result.scores
    w = out.result.winner
    winner = "draw" if w is None else f"player {w} ({names[w]})"
    print(f"player 0 ({names[0]}) {s0} - {s1} player 1 ({names[1]})   winner: {winner}")
    if any(out.errors):
        print(f"bot errors: {names[0]}={out.errors[0]}, {names[1]}={out.errors[1]}")

    if args.out:
        replay.save(out.replay, Path(args.out))
        print(f"replay saved to {args.out}")
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    bot_a, bot_b = load_bot(args.bot_a), load_bot(args.bot_b)
    name_a, name_b = Path(args.bot_a).stem, Path(args.bot_b).stem
    seeds = range(args.start_seed, args.start_seed + args.seeds)
    started = time.perf_counter()
    r = benchmark(bot_a, bot_b, seeds)
    elapsed = time.perf_counter() - started
    print(f"{name_a} vs {name_b}: {r.games} games ({args.seeds} seeds x both sides)")
    print(f"  wins {r.wins}  draws {r.draws}  losses {r.losses}  ->  win rate {r.win_rate:.1%}")
    if r.errors:
        print(f"  {name_a} crashed on {r.errors} turns")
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

    v = sub.add_parser("verify", help="re-simulate a replay and check it is genuine")
    v.add_argument("replay")
    v.set_defaults(func=cmd_verify)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
