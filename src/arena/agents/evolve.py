"""The evolution run: play, study, rewrite, test, and again.

Each generation starts with fresh matches, so the models always study how their bots play now.
Then every bot gets one rewrite, and only keeps it if it passes the test in tournament/gate.py.

A run takes hours, so it has to survive being stopped: by Ctrl+C, a crash, the daily spending limit
or a computer that was shut down. Every finished piece of work is saved at once, and a new start
looks at what is there and does the rest. Nothing is paid for twice.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from arena.agents.llm import MeteredLLM
from arena.agents.study import study_season
from arena.agents.writer import revise_bot
from arena.tournament.gate import judge_version, other_bots
from arena.tournament.season import run_season
from arena.tournament.store import BotVersion, Evolution, Step, Store

MATCHES_PER_GENERATION = 100  # about; everybody meets at least twice, once from each side


def start(
    store: Store,
    bots: Sequence[BotVersion],
    generations: int,
    held_out: Sequence[BotVersion] = (),
    strict: bool = False,
    reports: bool = True,
) -> Evolution:
    """Prepare a run. The bots evolve, and everyone else from the latest season stays the same.

    Those others are what progress is measured against: if everybody changed at the same time, a
    better win rate could also mean that the opponents got worse.

    The settings are saved with the run, so continuing it can't mix them up:
    - held_out: bots that stay away, so the exam can use them (see tournament/exam.py)
    - strict: a new version must be clearly better against bots that never change, too
    - reports: whether the models read why they lost, or only the results
    """
    if generations < 1:
        raise ValueError("there must be at least one generation")
    names = {bot.bot for bot in bots}
    if not names or len(names) != len(bots):
        raise ValueError("name one or more different bots")
    for bot in bots:
        if bot.author == "human":
            raise ValueError(f"{bot.bot} was written by a human, so no model can revise it")
    away = {bot.bot for bot in held_out}
    if both := names & away:
        raise ValueError(f"{', '.join(sorted(both))} can't evolve and be held out")
    season = store.last_rated_season()
    others = other_bots(store, season, "") if season else []
    field = [v for v in others if v.bot not in names | away]
    if not field:
        raise ValueError("there is no finished season with other bots to play against")
    return store.start_evolution(bots, field, generations, held_out, strict, reports)


def is_finished(store: Store, run: Evolution) -> bool:
    steps = store.steps(run.id)
    return len(steps) == run.generations * len(run.bots) and all(
        step.version_id is None or step.version_id in store.verdicts(bot)
        for (_, bot), step in steps.items()
    )


def evolve(
    store: Store, llm: MeteredLLM, run: Evolution, say: Callable[[str], None] = lambda text: None
) -> None:
    """Do everything in this run that isn't done yet.

    Raises LLMError and SandboxError like the functions it uses. Calling it again continues.
    """
    for generation in range(1, run.generations + 1):
        steps = store.steps(run.id)
        season = store.evolution_season(run.id, generation)
        if season is None:
            say(f"generation {generation} of {run.generations}: playing a season")
            evolving = [_current(store, bot) for bot in run.bots]
            field = [store.version(version_id) for version_id in run.field]
            season = run_season(store, evolving + field, MATCHES_PER_GENERATION, focus=evolving)
            store.save_evolution_season(run.id, generation, season)
        for bot in run.bots:
            step = steps.get((generation, bot))
            if step is None:
                step = _rewrite(store, llm, run, bot, season, say)
                store.save_step(run.id, generation, bot, step)
            if step.version_id is None or step.version_id in store.verdicts(bot):
                continue
            _judge(store, run, store.version(step.version_id), season, say)


def _rewrite(
    store: Store,
    llm: MeteredLLM,
    run: Evolution,
    bot: str,
    season: int,
    say: Callable[[str], None],
) -> Step:
    """Have the model write the next version. It counts as this generation's step even if it
    fails, because otherwise one hopeless bot could use up the whole budget."""
    version = _current(store, bot)
    study = study_season(store, season, version.id, details=run.reports)
    if not study.losses:
        say(f"{bot} v{version.number} lost no matches, so there is nothing to learn")
        return Step(None, "it lost no matches")
    result = revise_bot(llm, version, study, store.versions(bot), store.verdicts(bot))
    if result.bot is None:
        say(f"{bot} v{version.number}: no try gave a working bot")
        return Step(None, "no try gave a working bot")
    new = store.add_version(bot, result.bot.code, version.author, version.id, result.bot.notes)
    store.finish_trace(result.trace_id, new.id)
    say(f"{bot} v{new.number}, a change to v{version.number}: {' '.join(new.notes.split())}")
    return Step(new.id, None)


def _judge(
    store: Store, run: Evolution, new: BotVersion, season: int, say: Callable[[str], None]
) -> None:
    assert new.parent_id is not None
    if run.strict:
        others = _never_changing(store, run, new.bot)
    else:
        others = other_bots(store, season, new.bot)
    parent = store.version(new.parent_id)
    verdict = judge_version(parent, new, others, must_improve=run.strict)
    store.save_verdict(new.id, verdict)
    decision = "KEPT" if verdict.accepted else "REJECTED"
    say(f"{new.bot} v{new.number} {decision}: it {verdict.reason}")


def _never_changing(store: Store, run: Evolution, bot: str) -> list[BotVersion]:
    """The field, and the other evolving bots as they were at the start. Many bots in the field are
    beaten by every version, which says nothing. The starting versions are closer in strength."""
    starts = [store.version(version_id) for version_id in run.starts]
    field = [store.version(version_id) for version_id in run.field]
    return field + [version for version in starts if version.bot != bot]


def _current(store: Store, bot: str) -> BotVersion:
    version = store.current(bot)
    assert version is not None  # it had one when the run started, and versions are never deleted
    return version


def summary(store: Store, run: Evolution) -> list[str]:
    """One line per bot: what happened in each generation."""
    steps = store.steps(run.id)
    lines = []
    for bot in run.bots:
        verdicts = store.verdicts(bot)
        parts = []
        for generation in range(1, run.generations + 1):
            step = steps.get((generation, bot))
            if step is None or (step.version_id is not None and step.version_id not in verdicts):
                parts.append("?")
            elif step.version_id is None:
                parts.append("-")
            elif verdicts[step.version_id].accepted:
                parts.append(f"v{store.version(step.version_id).number}")
            else:
                parts.append("x")
        lines.append(f"{bot}: {' '.join(parts)}   now v{_current(store, bot).number}")
    return lines
