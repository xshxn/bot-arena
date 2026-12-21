"""Command-line interface.

arena match bots/random_bot.py bots/random_bot.py --seed 42
arena match bots/a.py bots/b.py --out data/replays/a_vs_b.json
arena verify data/replays/a_vs_b.json
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
from pathlib import Path

from arena import replay
from arena.engine.state import GameConfig
from arena.match import load_bot, run_match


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

    v = sub.add_parser("verify", help="re-simulate a replay and check it is genuine")
    v.add_argument("replay")
    v.set_defaults(func=cmd_verify)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
