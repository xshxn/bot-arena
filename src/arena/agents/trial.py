"""Try out a new bot in the sandbox: does it work, and does it beat the example bot?"""

from __future__ import annotations

from arena.agents.checks import SEEDS, TrialMatch, judge
from arena.agents.prompt import EXAMPLE
from arena.engine.state import GameConfig
from arena.tournament.pool import Job, play_all
from arena.tournament.store import BotVersion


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
