"""Command-line interface.

arena match bots/random_bot.py bots/random_bot.py --seed 42
arena match bots/a.py bots/b.py --out data/replays/a_vs_b.json
arena verify data/replays/a_vs_b.json
arena bench bots/greedy_bot.py bots/random_bot.py --seeds 50
arena season bots/*.py --matches 500
arena leaderboard
arena ask gpt-6-luna "Say hi"
arena write gpt-6-luna --count 3
arena show gpt-6-luna-1
arena trace gpt-6-luna-1@2
arena study gpt-6-luna-1
arena revise gpt-6-luna-1
arena judge gpt-6-luna-1@2
arena evolve gpt-6-luna-1 claude-haiku-5-5-1 --generations 10 --hold-out collector_bot
arena exam
arena season bots/*.py gpt-6-luna-1

Bots run in Docker containers. Add --no-sandbox to run them directly in this process:
faster, but only for code you trust. A season always uses the sandbox.
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from arena import replay
from arena.engine.state import GameConfig
from arena.match import Bot, benchmark, load_bot, run_match
from arena.runner.errors import SandboxError
from arena.runner.sandbox import SandboxedBot
from arena.tournament.exam import SEEDS as EXAM_SEEDS
from arena.tournament.exam import ExamResult, take_exam
from arena.tournament.gate import judge_version, other_bots
from arena.tournament.season import run_season, standings
from arena.tournament.store import BotVersion, CallRecord, Evolution, Store, Trace

if TYPE_CHECKING:
    from arena.agents import writer

DEFAULT_DB = "data/arena.db"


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


def find_bot(store: Store, bot: str) -> BotVersion:
    """A .py file, which is saved if it's new, or the name of a saved bot.

    That means the version in use; add @2 for version 2, whatever became of it."""
    if bot.endswith(".py"):
        return store.add_version(Path(bot).stem, Path(bot).read_text())
    name, at, number = bot.partition("@")
    current = store.current(name)
    if current is None:
        raise ValueError(f"there is no saved bot called {name!r} (files must end in .py)")
    if not at:
        return current
    for version in store.versions(name):
        if str(version.number) == number:
            return version
    raise ValueError(f"{name} has no version {number!r}")


def cmd_season(args: argparse.Namespace) -> int:
    started = time.perf_counter()

    def show_progress(done: int, total: int) -> None:
        if done * 10 // total > (done - 1) * 10 // total:  # every 10%
            print(f"  {done}/{total} matches, {time.perf_counter() - started:.0f}s", flush=True)

    with Store(args.db) as store:
        versions = [find_bot(store, bot) for bot in args.bots]
        try:
            season = run_season(
                store, versions, args.matches, args.workers, on_progress=show_progress
            )
        except KeyboardInterrupt:
            print("stopped: finished matches are saved, but there are no ratings", file=sys.stderr)
            return 130
        print_leaderboard(store, season)
    return 0


def cmd_leaderboard(args: argparse.Namespace) -> int:
    if not Path(args.db).exists():
        raise ValueError(f"no finished season{_number(args.season)}: {args.db} doesn't exist yet")
    with Store(args.db) as store:
        season = args.season or store.last_rated_season()
        if season is None or not store.ratings(season):
            raise ValueError(f"no finished season{_number(args.season)} in {args.db}")
        print_leaderboard(store, season)
    return 0


def _number(season: int | None) -> str:
    return f" {season}" if season else ""


def print_leaderboard(store: Store, season: int) -> None:
    table = standings(store, season)
    names = [f"{s.version.bot} v{s.version.number}" for s in table]
    width = max(map(len, names))
    print(f"\nseason {season}: {sum(s.rating.games for s in table) // 2} matches")
    print(f"  #  {'bot':{width}}  score  skill  +/-   win-draw-loss  failed turns")
    for rank, (name, s) in enumerate(zip(names, table, strict=True), start=1):
        record = f"{s.wins}-{s.draws}-{s.losses}"
        failed = f"{s.errors}" + (f" ({s.forfeits} forfeits)" if s.forfeits else "")
        print(
            f"{rank:3}  {name:{width}}  {s.rating.score:5.1f}  {s.rating.mu:5.1f}"
            f"  {s.rating.sigma:3.1f}  {record:>13}  {failed}"
        )
    print("score = skill - 3 x uncertainty (+/-)")


def cmd_ask(args: argparse.Namespace) -> int:
    from arena.agents import llm  # slow to import, and no other command needs it

    with Store(args.db) as store:
        ai = llm.MeteredLLM(llm.OpenCodeClient(), store)
        try:
            reply = ai.ask(args.model, [{"role": "user", "content": args.prompt}], task="ask")
        except llm.LLMError as error:
            print(f"error: {_safe_to_print(str(error))}", file=sys.stderr)
            return 2
        print(_safe_to_print(reply.text))
        print(
            f"\n{reply.input_tokens} tokens in, {reply.output_tokens} out, {_cost(reply.cost)}"
            f"  (today: ${store.spent_today():.6f} of ${ai.limit:.2f})"
        )
    return 0


def cmd_write(args: argparse.Namespace) -> int:
    from arena.agents import llm, writer  # slow to import

    failures = 0
    with Store(args.db) as store:
        ai = llm.MeteredLLM(llm.OpenCodeClient(), store)
        for _ in range(args.count):
            name = store.unused_name(args.model)
            print(name, flush=True)
            try:
                result = writer.write_bot(ai, args.model, name, on_try=_show_try)
            except llm.LLMError as error:
                print(f"error: {_safe_to_print(str(error))}", file=sys.stderr)
                return 2
            cost = _cost(result.cost)
            if result.bot is None:
                failures += 1
                print(f"  not saved: no try passed ({cost})")
                continue
            bot = store.add_version(
                name, result.bot.code, author=args.model, notes=result.bot.notes
            )
            store.finish_trace(result.trace_id, bot.id)
            print(f"  saved ({cost}). {_safe_to_print(result.bot.notes)}")
        print(f"today: ${store.spent_today():.6f} of ${ai.limit:.2f}")
    return 1 if failures else 0


def cmd_show(args: argparse.Namespace) -> int:
    with Store(args.db) as store:
        version = find_bot(store, args.bot)
        verdict = store.verdicts(version.bot).get(version.id)
    print(f"# {version.bot} v{version.number}, by {version.author}")
    if verdict:
        print(f"# {'kept' if verdict.accepted else 'rejected'}: it {verdict.reason}")
    for line in _safe_to_print(version.notes).splitlines():
        print(f"# {line}")
    print(f"\n{_safe_to_print(version.code)}")
    return 0


def cmd_trace(args: argparse.Namespace) -> int:
    name, at, number = args.bot.partition("@")
    with Store(args.db) as store:
        traces = store.traces(name)
        if not traces:
            raise ValueError(
                f"there are no traces of {name!r} (bots from before traces were added have none)"
            )
        if args.id is not None:
            chosen = [trace for trace in traces if trace.id == args.id]
            missing = f"{name} has no trace {args.id}"
        elif at:
            version = find_bot(store, args.bot)
            chosen = [trace for trace in traces if trace.version_id == version.id]
            missing = f"there is no trace of how {name} v{number} was made"
        else:
            for trace in traces:
                print(_trace_line(store, trace))
            print(f"\nmore about one of them: arena trace {name} --id {traces[-1].id}")
            return 0
        if not chosen:
            raise ValueError(missing)
        _print_trace(store, chosen[-1], args.full)
    return 0


def _trace_line(store: Store, trace: Trace) -> str:
    """For example: trace 7: v2 -> v3, rejected (2 tries, $0.002345)."""
    change = "new bot" if trace.parent_id is None else f"v{store.version(trace.parent_id).number}"
    if trace.version_id is None:
        gave_up = trace.tries and all(t.passed is False for t in trace.tries)
        result = "no try gave a working bot" if gave_up else "stopped before it was finished"
    else:
        version = store.version(trace.version_id)
        verdict = store.verdicts(version.bot).get(version.id)
        change += f" -> v{version.number}"
        if verdict:
            result = "kept" if verdict.accepted else "rejected"
        else:
            result = "saved" if trace.parent_id is None else "not judged yet"
    count = f"{len(trace.tries)} {'try' if len(trace.tries) == 1 else 'tries'}"
    cost = _total_cost([call for t in trace.tries for call in t.calls])
    return f"trace {trace.id}: {change}, {result} ({count}, {cost})"


def _total_cost(calls: list[CallRecord]) -> str:
    known = sum(call.cost for call in calls if call.cost is not None)
    unknown = sum(call.cost is None for call in calls)
    return f"${known:.6f}" + (f" + {unknown} of unknown cost" if unknown else "")


def _print_trace(store: Store, trace: Trace, full: bool) -> None:
    print(f"{trace.bot}, {_trace_line(store, trace)}, started {trace.started_at} UTC")
    for attempt in trace.tries:
        print(f"\n=== try {attempt.number} ===")
        for call in attempt.calls:
            if call.status == "ok":
                print(
                    f"{call.model}: {call.input_tokens} tokens in, {call.output_tokens} out, "
                    f"{_cost(call.cost)}, {call.seconds:.1f}s"
                )
            else:
                reason = _safe_to_print(call.error or "no answer before the program stopped")
                print(f"{call.model}: request {call.status}: {reason} ({_cost(call.cost)})")
        if full and attempt.calls:
            messages, reply = store.conversation(attempt.calls[-1].id)
            # Later tries repeat the whole conversation, so only show what was new.
            for message in messages if attempt.number == 1 else messages[-1:]:
                print(f"\n--- {message['role']} ---\n{_safe_to_print(message['content'])}")
            print(f"\n--- reply ---\n{_safe_to_print(reply or '(none)')}\n")
        if attempt.passed is None:
            print("not tested")
        else:
            print("passed" if attempt.passed else f"refused: {_safe_to_print(attempt.problem)}")
    if trace.version_id is not None:
        version = store.version(trace.version_id)
        verdict = store.verdicts(version.bot).get(version.id)
        print(f"\n=== v{version.number} ===\n{_safe_to_print(version.notes)}")
        if verdict:
            print(f"\n{'KEPT' if verdict.accepted else 'REJECTED'}: it {verdict.reason}")
        print(f"\nits code: arena show {version.bot}@{version.number}")
    if not full:
        print("the prompts and replies: add --full")


def cmd_revise(args: argparse.Namespace) -> int:
    from arena.agents import llm, study, writer  # slow to import

    with Store(args.db) as store:
        version = find_bot(store, args.bot)
        if version.author == "human":
            raise ValueError(f"{version.bot} was written by a human, so no model can revise it")
        season = _season_played(store, version, args.season)
        studied = study.study_season(store, season, version.id)
        history = store.versions(version.bot)
        ai = llm.MeteredLLM(llm.OpenCodeClient(), store)
        print(f"{version.bot} v{version.number}, using its matches from season {season}")
        try:
            result = writer.revise_bot(
                ai, version, studied, history, store.verdicts(version.bot), on_try=_show_try
            )
        except llm.LLMError as error:
            print(f"error: {_safe_to_print(str(error))}", file=sys.stderr)
            return 2
        if result.bot is None:
            print(f"  not saved: no try passed ({_cost(result.cost)})")
            return 1
        new = store.add_version(
            version.bot, result.bot.code, version.author, version.id, result.bot.notes
        )
        store.finish_trace(result.trace_id, new.id)
        print(f"  saved as v{new.number} ({_cost(result.cost)})\n{_safe_to_print(new.notes)}")
        return _judge(store, version, new, season)


def cmd_judge(args: argparse.Namespace) -> int:
    with Store(args.db) as store:
        new = find_bot(store, args.bot)
        if new.parent_id is None:
            raise ValueError(f"{new.bot} v{new.number} isn't a change to an older version")
        if new.id in store.verdicts(new.bot):
            raise ValueError(f"{new.bot} v{new.number} was judged already")
        season = args.season or store.last_rated_season()
        if season is None:
            raise ValueError("there is no finished season to take the other bots from")
        return _judge(store, store.version(new.parent_id), new, season)


def cmd_evolve(args: argparse.Namespace) -> int:
    from arena.agents import evolve, llm  # slow to import

    with Store(args.db) as store:
        run = store.last_evolution()
        if run is None or evolve.is_finished(store, run):
            if not args.bots:
                raise ValueError("which bots should evolve? (no earlier run is waiting)")
            run = evolve.start(
                store,
                [find_bot(store, b) for b in args.bots],
                args.generations,
                held_out=[find_bot(store, b) for b in args.hold_out],
                strict=args.strict,
                reports=args.reports,
            )
        elif args.bots and set(args.bots) != set(run.bots):
            raise ValueError(
                f"the run with {', '.join(run.bots)} isn't finished. Continue it with: arena evolve"
            )
        elif args.hold_out or args.strict or not args.reports:
            raise ValueError(
                "an unfinished run keeps the settings it started with. "
                "Continue it with: arena evolve"
            )
        else:
            print(f"continuing the run with {', '.join(run.bots)}")
        for line in _settings(store, run):
            print(line)
        ai = llm.MeteredLLM(llm.OpenCodeClient(), store)
        try:
            evolve.evolve(store, ai, run, _say)
        except (KeyboardInterrupt, llm.LLMError, SandboxError) as error:
            print(f"stopped: {_safe_to_print(str(error)) or 'by you'}", file=sys.stderr)
            print("everything so far is saved. Continue with: arena evolve", file=sys.stderr)
            return 130 if isinstance(error, KeyboardInterrupt) else 2
        print("\nEach generation: the version that was kept, x = rejected, - = no new version")
        for line in evolve.summary(store, run):
            print(line)
        print(f"today: ${store.spent_today():.6f} of ${ai.limit:.2f}")
    return 0


def _settings(store: Store, run: Evolution) -> list[str]:
    lines = []
    if run.held_out:
        names = ", ".join(store.version(version_id).bot for version_id in run.held_out)
        lines.append(f"held out for the exam: {names}")
    if run.strict:
        lines.append("a new version must be clearly better against bots that never change")
    if not run.reports:
        lines.append("the models see only the results of their matches, not the reports")
    return lines


def cmd_exam(args: argparse.Namespace) -> int:
    with Store(args.db) as store:
        run = store.last_evolution()
        if run is None:
            raise ValueError("there is no evolution run to examine")
        if not run.held_out:
            raise ValueError("no bots were held out of the last run (see arena evolve --hold-out)")
        if unknown := set(args.bots) - set(run.bots):
            raise ValueError(f"not in the last run: {', '.join(sorted(unknown))}")
        opponents = [store.version(version_id) for version_id in run.held_out]
        print(f"against {', '.join(v.bot for v in opponents)}, which these bots have never met")
        for bot, start_id in zip(run.bots, run.starts, strict=True):
            if args.bots and bot not in args.bots:
                continue
            old, new = store.version(start_id), store.current(bot)
            assert new is not None  # it had a version when the run started
            if new.id == old.id:
                print(f"\n{bot}: still v{old.number}, so there is nothing to compare")
                continue
            results = take_exam(old, new, opponents, args.seeds)
            store.save_exam(old.id, new.id, results)
            print(f"\n{bot}: v{old.number} -> v{new.number}")
            for opponent in opponents:
                print(f"  {_exam_line(opponent.bot, results[opponent.id])}")
            total = sum(results.values(), ExamResult(0, 0, 0, 0, 0))
            print(f"  {_exam_line('all', total)}")
            print(f"  {_exam_conclusion(total)}", flush=True)
    return 0


def _exam_line(name: str, r: ExamResult) -> str:
    return f"{name}: won {r.old_wins} -> {r.new_wins} of {r.games}"


def _exam_conclusion(r: ExamResult) -> str:
    if r.chance >= 0.05:
        word = "no clear difference"
    else:
        word = "stronger" if r.better > r.worse else "weaker"
    changed = f"{r.better} games turned into wins, {r.worse} into losses or draws"
    return f"{word}: {changed} (p = {r.chance:.3f})"


def _say(text: str) -> None:
    print(f"[{time.strftime('%H:%M')}] {_safe_to_print(text)}", flush=True)


def _judge(store: Store, old: BotVersion, new: BotVersion, season: int) -> int:
    """Find out whether `new` is better than `old`, save the verdict and print it."""
    others = other_bots(store, season, new.bot)
    try:
        verdict = judge_version(
            old, new, others, on_step=lambda text: print(f"  playing {text}...", flush=True)
        )
    except KeyboardInterrupt:
        print(
            f"stopped: v{old.number} stays in use. To judge v{new.number} later: "
            f"arena judge {new.bot}@{new.number}",
            file=sys.stderr,
        )
        return 130
    store.save_verdict(new.id, verdict)
    print(f"v{new.number} {'KEPT' if verdict.accepted else 'REJECTED'}: it {verdict.reason}")
    return 0


def _show_try(number: int, attempt: writer.Try) -> None:
    print(f"  try {number}: {_safe_to_print(attempt.problem or 'passed')}", flush=True)


def _cost(dollars: float | None) -> str:
    return "unknown cost" if dollars is None else f"${dollars:.6f}"


def _season_played(store: Store, version: BotVersion, season: int | None) -> int:
    """The season asked for, or else the latest one, if this version played in it."""
    season = season or store.last_rated_season()
    if season is None or version.id not in store.ratings(season):
        where = f"season {season}" if season else "any finished season"
        raise ValueError(f"{version.bot} v{version.number} didn't play in {where}")
    return season


def cmd_study(args: argparse.Namespace) -> int:
    from arena.agents import study

    with Store(args.db) as store:
        version = find_bot(store, args.bot)
        season = _season_played(store, version, args.season)
        overview, reports = study.study_season(store, season, version.id)
    print(
        f"{version.bot} v{version.number}, season {season}: {len(reports) or 'no'} losses to study"
    )
    print(f"\n{_safe_to_print(overview)}")
    for number, text in enumerate(reports, start=1):
        print(f"\n--- loss {number} ---\n{_safe_to_print(text)}")
    return 0


def _safe_to_print(text: str) -> str:
    """Remove control characters. A terminal obeys some of them: they can hide or fake output."""
    return "".join(c for c in text if c.isprintable() or c in "\n\t")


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

    s = sub.add_parser("season", help="every bot plays every other bot; then rate them all")
    s.add_argument("bots", nargs="+", help="bot files, or names of saved bots")
    s.add_argument("--matches", type=int, default=500, help="roughly how many (default 500)")
    s.add_argument("--workers", type=int, help="matches at once (default: depends on the machine)")
    s.set_defaults(func=cmd_season)

    t = sub.add_parser("leaderboard", help="show a season's rankings")
    t.add_argument("--season", type=int, help="which one (default: the latest finished)")
    t.set_defaults(func=cmd_leaderboard)

    a = sub.add_parser("ask", help="send one message to a language model (costs money)")
    a.add_argument("model", help="for example gpt-6-luna")
    a.add_argument("prompt")
    a.set_defaults(func=cmd_ask)

    w = sub.add_parser("write", help="have a language model write bots (costs money)")
    w.add_argument("model", help="for example gpt-6-luna")
    w.add_argument("--count", type=int, default=1, help="how many bots (default 1)")
    w.set_defaults(func=cmd_write)

    c = sub.add_parser("show", help="print the code of a saved bot")
    c.add_argument("bot", help="its name, for example gpt-6-luna-1")
    c.set_defaults(func=cmd_show)

    x = sub.add_parser("trace", help="show how a model wrote or changed a bot, step by step")
    x.add_argument("bot", help="gpt-6-luna-1 lists every change; gpt-6-luna-1@2 explains one")
    x.add_argument("--id", type=int, help="explain this trace, even if no version came of it")
    x.add_argument("--full", action="store_true", help="include the prompts and replies")
    x.set_defaults(func=cmd_trace)

    d = sub.add_parser("study", help="explain a saved bot's losses in a season")
    d.add_argument("bot", help="its name, for example gpt-6-luna-1")
    d.add_argument("--season", type=int, help="default: the latest finished season")
    d.set_defaults(func=cmd_study)

    r = sub.add_parser(
        "revise", help="have a bot's model improve it, and test the result (costs money)"
    )
    r.add_argument("bot", help="its name, for example gpt-6-luna-1")
    r.add_argument("--season", type=int, help="learn from this one (default: the latest)")
    r.set_defaults(func=cmd_revise)

    j = sub.add_parser("judge", help="test if a new version is better than the one it came from")
    j.add_argument("bot", help="name and version, for example gpt-6-luna-1@2")
    j.add_argument("--season", type=int, help="take the other bots from this one")
    j.set_defaults(func=cmd_judge)

    e = sub.add_parser("evolve", help="improve bots over many generations (costs money)")
    e.add_argument("bots", nargs="*", help="saved bots; leave out to continue the last run")
    e.add_argument("--generations", type=int, default=10, help="default 10")
    e.add_argument(
        "--hold-out",
        nargs="+",
        default=[],
        metavar="BOT",
        help="keep these bots away from the run, for arena exam",
    )
    e.add_argument(
        "--strict",
        action="store_true",
        help="a new version must also be clearly better against bots that never change",
    )
    e.add_argument(
        "--no-reports",
        dest="reports",
        action="store_false",
        help="tell the models only their results, not why they lost",
    )
    e.set_defaults(func=cmd_evolve)

    q = sub.add_parser("exam", help="test the last run's bots against bots they have never met")
    q.add_argument("bots", nargs="*", help="only these (default: all that evolved)")
    q.add_argument(
        "--seeds", type=int, default=EXAM_SEEDS, help=f"maps per opponent (default {EXAM_SEEDS})"
    )
    q.set_defaults(func=cmd_exam)

    for command in (s, t, a, w, c, x, d, r, j, e, q):
        command.add_argument("--db", default=DEFAULT_DB, help=f"database (default {DEFAULT_DB})")

    v = sub.add_parser("verify", help="re-simulate a replay and check it is genuine")
    v.add_argument("replay")
    v.set_defaults(func=cmd_verify)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except SandboxError as error:
        print(f"sandbox error: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:  # a missing file, or input that makes no sense
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
