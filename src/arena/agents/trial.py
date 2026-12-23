"""Try out a new bot: does it work, and does it play better than moving at random?

"No errors" isn't enough. A bot can run perfectly and still do nothing useful, for example by
working out a good target and then forgetting to walk towards it. So it also has to win.
"""

from __future__ import annotations

from collections.abc import Sequence
from statistics import fmean
from typing import NamedTuple

from arena.agents.prompt import EXAMPLE
from arena.engine.state import GameConfig
from arena.match import MatchOutcome
from arena.tournament.pool import Job, play_all
from arena.tournament.store import BotVersion

SEEDS = (1, 2)  # each is played from both sides, so this makes 4 matches
WINS_NEEDED = 3


class TrialMatch(NamedTuple):
    side: int  # which player the new bot was: 0 or 1
    outcome: MatchOutcome


def try_out(code: str, config: GameConfig | None = None) -> str | None:
    """Play the bot against the example bot, in the sandbox. Returns what is wrong with it, in
    words for the model that wrote it, or None if it passed.

    Raises SandboxError if Docker fails, because that says nothing about the bot.
    """
    # These two are never saved, so the ids only have to differ.
    new = BotVersion(1, "new bot", "", 1, code, None, "")
    example = BotVersion(2, "example bot", "", 1, EXAMPLE.read_text(), None, "")
    jobs = [Job(sides, s) for s in SEEDS for sides in ((new, example), (example, new))]
    return judge([TrialMatch(j.versions.index(new), o) for j, o in play_all(jobs, config=config)])


def judge(matches: Sequence[TrialMatch]) -> str | None:
    """What is wrong with a bot that played these matches, or None."""
    failed = [m for m in matches if m.outcome.errors[m.side]]
    if failed:
        # Failures first: a bot that crashes usually loses as well, but that isn't the cause.
        worst = max(failed, key=lambda m: m.outcome.errors[m.side])
        turns = worst.outcome.errors[worst.side]
        forfeit = " and forfeited" if worst.side in worst.outcome.result.forfeits else ""
        return (
            f"In a test match, your bot failed on {turns} turn{'s' * (turns > 1)}{forfeit}. "
            f"The last error was: {worst.outcome.last_error[worst.side]}"
        )

    wins = sum(m.outcome.result.winner == m.side for m in matches)
    if wins >= WINS_NEEDED:
        return None
    mine = fmean(m.outcome.result.scores[m.side] for m in matches)
    theirs = fmean(m.outcome.result.scores[1 - m.side] for m in matches)
    return (
        f"Your bot ran without errors, but won only {wins} of {len(matches)} test matches against "
        f"the example bot, which moves at random. So it probably doesn't do what you intended. "
        f"On average it ended with {mine:.0f} painted cells (the example bot: {theirs:.0f}) and "
        f"{fmean(_units_at_the_end(m) for m in matches):.1f} units."
    )


def _units_at_the_end(match: TrialMatch) -> int:
    replay = match.outcome.replay
    last = replay["turns"][-1] if replay["turns"] else replay["initial"]
    return sum(owner == match.side for _, owner, _, _ in last["units"])
