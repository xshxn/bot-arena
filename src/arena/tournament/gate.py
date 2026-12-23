"""Decide whether a new version of a bot replaces the old one.

A new version has to pass two checks:

1. It beats the old version more often than luck would explain.
2. It isn't clearly worse against everyone else. Otherwise a bot could learn to beat only itself.

Both use a sign test: if two versions were equally good, each match that separates them would be
a coin flip. So we ask how likely a result this good would be with a fair coin, and only believe
it below 5%. That also means that about 1 useless change in 20 gets past the first check by luck,
so a rating from a fresh season is still the real proof of progress.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from math import comb

from arena.engine.state import GameConfig
from arena.tournament.pool import Job, play_all
from arena.tournament.store import BotVersion, Store, Verdict

DUEL_MATCHES = 100
FIELD_MATCHES = 100  # about this many for each version
LUCK = 0.05

# Every version is judged on its own seeds, far away from those of the seasons. With the same
# seeds each time, bots could slowly adapt to those particular games.
FIRST_SEED = 1_000_000_000
SEEDS_PER_VERSION = 1_000


def wins_needed(matches: int) -> int:
    """The fewest wins that luck alone would reach less than 5% of the time.

    With 5 or more matches this can be reached; with fewer, not even winning all is convincing.
    """
    chance = 0.0
    for wins in range(matches, -1, -1):
        chance += comb(matches, wins) / 2**matches
        if chance >= LUCK:
            return wins + 1
    raise AssertionError("the chances of all results add up to 1")


def judge_version(
    old: BotVersion,
    new: BotVersion,
    others: Sequence[BotVersion],
    workers: int | None = None,
    config: GameConfig | None = None,
    on_step: Callable[[str], None] = lambda text: None,
) -> Verdict:
    """Play the matches and decide. Raises SandboxError if Docker fails; then nothing is known."""
    first = FIRST_SEED + new.id * SEEDS_PER_VERSION

    on_step(f"{DUEL_MATCHES} matches against v{old.number}")
    seeds = range(first, first + DUEL_MATCHES // 2)
    jobs = [Job(sides, seed) for seed in seeds for sides in ((new, old), (old, new))]
    wins = losses = draws = 0
    for job, outcome in play_all(jobs, workers, config):
        winner = outcome.result.winner
        wins += winner == job.versions.index(new)
        losses += winner == job.versions.index(old)
        draws += winner is None

    needed = wins_needed(wins + losses)
    duel = f"won {wins} and lost {losses} of {len(jobs)} matches against v{old.number}"
    if wins < needed:
        # No need for the second check. Most versions end here, so this saves a lot of time.
        reason = f"{duel}; it needed {needed} wins to rule out luck"
        return Verdict(False, reason, wins, losses, draws, 0, 0)
    if not others:
        return Verdict(True, duel, wins, losses, draws, 0, 0)

    per_seed = 2 * len(others)
    count = max(1, round(FIELD_MATCHES / per_seed))
    on_step(f"{2 * count * per_seed} matches against {len(others)} other bots")
    better, worse = _compare_on_others(
        old, new, others, range(first, first + count), workers, config
    )
    field = (
        f"in the same {count * per_seed} matches against other bots, it won {better} that "
        f"v{old.number} didn't, and failed to win {worse} that v{old.number} won"
    )
    accepted = worse < wins_needed(better + worse)
    joined = f"{duel}; {field}" if accepted else f"{duel}, but {field}"
    return Verdict(accepted, joined, wins, losses, draws, better, worse)


def _compare_on_others(
    old: BotVersion,
    new: BotVersion,
    others: Sequence[BotVersion],
    seeds: Sequence[int],
    workers: int | None,
    config: GameConfig | None,
) -> tuple[int, int]:
    """Both versions play the same games: same opponents, seeds and sides. Returns how many only
    the new one won, and how many only the old one won.

    Games that both win or both lose say nothing about which is better, so ignoring them removes
    most of the noise that comes from easy and hard opponents.
    """
    jobs = [
        Job(sides, seed)
        for seed in seeds
        for other in others
        for version in (old, new)
        for sides in ((version, other), (other, version))
    ]
    won: dict[tuple[int, int, int, int], bool] = {}
    for job, outcome in play_all(jobs, workers, config):
        side = 0 if job.versions[0] in (old, new) else 1
        version, other = job.versions[side], job.versions[1 - side]
        won[version.id, other.id, side, job.seed] = outcome.result.winner == side
    pairs = [(won[old.id, *game], won[new.id, *game]) for v, *game in won if v == new.id]
    return pairs.count((False, True)), pairs.count((True, False))


def other_bots(store: Store, season: int, bot: str) -> list[BotVersion]:
    """Everyone who played in a season, except versions of this bot."""
    versions = [store.version(version_id) for version_id in store.ratings(season)]
    return [version for version in versions if version.bot != bot]
