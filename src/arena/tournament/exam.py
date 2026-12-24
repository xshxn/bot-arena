"""The exam: did a bot really get stronger over a whole evolution run?

Its opponents are bots that were held out: the evolving bots never met them, their reports never
mentioned them, and no version was chosen for beating them. So a better result can't come from
getting used to certain opponents. It's the same idea as test data in machine learning, and it
only works once: decide with it, and it has become training data.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import comb

from arena.engine.state import GameConfig
from arena.tournament.gate import paired_games
from arena.tournament.store import BotVersion

SEEDS = 20  # each is played from both sides, so 40 games per opponent for each version
# The same maps for every bot, so results can be compared. No season or test comes near them.
FIRST_SEED = 3_000_000_000


@dataclass(frozen=True)
class ExamResult:
    """Two versions on the same games against one opponent, or added up over all of them."""

    games: int  # that each version played
    old_wins: int
    new_wins: int
    better: int  # games that only the new version won
    worse: int  # games that only the old version won

    def __add__(self, other: ExamResult) -> ExamResult:
        return ExamResult(
            self.games + other.games,
            self.old_wins + other.old_wins,
            self.new_wins + other.new_wins,
            self.better + other.better,
            self.worse + other.worse,
        )

    @property
    def chance(self) -> float:
        """How likely a difference at least this big would be, in either direction, if the two
        versions were equally good. Below 0.05 is usually taken as a real difference."""
        differ = self.better + self.worse
        most = max(self.better, self.worse)
        tail = sum(comb(differ, wins) for wins in range(most, differ + 1))
        return min(1.0, 2 * tail / 2**differ)


def take_exam(
    old: BotVersion,
    new: BotVersion,
    opponents: Sequence[BotVersion],
    seeds: int = SEEDS,
    workers: int | None = None,
    config: GameConfig | None = None,
) -> dict[int, ExamResult]:
    """Returns the result against each opponent, by version id."""
    if old.id == new.id:
        raise ValueError("the exam compares two different versions")
    games = paired_games(
        old, new, opponents, range(FIRST_SEED, FIRST_SEED + seeds), workers, config
    )
    results = {}
    for opponent in opponents:
        pairs = [(g.old_won, g.new_won) for g in games if g.other == opponent.id]
        results[opponent.id] = ExamResult(
            games=len(pairs),
            old_wins=sum(old_won for old_won, _ in pairs),
            new_wins=sum(new_won for _, new_won in pairs),
            better=pairs.count((False, True)),
            worse=pairs.count((True, False)),
        )
    return results
