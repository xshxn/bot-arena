"""A season: every bot plays every other bot equally often, then everyone gets a rating.

Each pair meets on several seeds and plays each seed twice, swapping sides, so nobody gains from
a lucky side or a lucky energy layout.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations

from arena.engine.state import GameConfig
from arena.tournament.pool import Job, play_all
from arena.tournament.ratings import leaderboard, rate
from arena.tournament.store import BotVersion, MatchRecord, Rating, Store

SEEDS_PER_SEASON = 100_000  # seasons use separate ranges, so they never replay the same games


def round_robin(
    versions: Sequence[BotVersion], seeds: Iterable[int], focus: Sequence[BotVersion] = ()
) -> list[Job]:
    """Every pair, on every seed, from both sides. With `focus`, only pairs that include one of
    those bots.

    Ordered seed by seed, so if a season is cut short, everyone has played about as much.
    """
    if len({v.id for v in versions}) != len(versions):
        raise ValueError("the same bot was entered twice")
    if len(versions) < 2:
        raise ValueError("a season needs at least two bots")
    return [
        Job(sides, seed)
        for seed in seeds
        for a, b in combinations(versions, 2)
        if not focus or a in focus or b in focus
        for sides in ((a, b), (b, a))
    ]


def seeds_needed(bots: int, matches: int, focus: int = 0) -> int:
    """How many seeds give about this many matches. At least one, so everybody meets."""
    others = bots - focus if focus else 0  # these don't play each other
    per_seed = bots * (bots - 1) - others * (others - 1)
    return max(1, round(matches / per_seed)) if per_seed else 1


def run_season(
    store: Store,
    versions: Sequence[BotVersion],
    matches: int = 500,
    workers: int | None = None,
    config: GameConfig | None = None,
    on_progress: Callable[[int, int], None] = lambda done, total: None,
    focus: Sequence[BotVersion] = (),
) -> int:
    """Play a season of about `matches` games, rate everyone, and return the season's number.

    Each result is saved as soon as it's in. If the season is stopped halfway, those stay in
    the database, but the season gets no ratings, so it never shows up as a leaderboard.
    """
    season = store.next_season()
    first = season * SEEDS_PER_SEASON
    seeds = seeds_needed(len(versions), matches, len(focus))
    jobs = round_robin(versions, range(first, first + seeds), focus)
    on_progress(0, len(jobs))
    for done, (job, outcome) in enumerate(play_all(jobs, workers, config), start=1):
        store.record_match(season, (job.versions[0].id, job.versions[1].id), outcome)
        on_progress(done, len(jobs))
    store.save_ratings(season, rate(store.matches(season)))
    return season


@dataclass(frozen=True)
class Standing:
    """One line of the leaderboard."""

    version: BotVersion
    rating: Rating
    wins: int
    draws: int
    losses: int
    forfeits: int
    errors: int  # turns lost to a crash or the time limit


def standings(store: Store, season: int) -> list[Standing]:
    """The season's leaderboard, best first."""
    matches = store.matches(season)
    return [
        _standing(store.version(version_id), rating, matches)
        for version_id, rating in leaderboard(store.ratings(season))
    ]


def _standing(version: BotVersion, rating: Rating, matches: list[MatchRecord]) -> Standing:
    wins = draws = losses = forfeits = errors = 0
    for match in matches:
        if version.id not in match.versions:
            continue
        side = match.versions.index(version.id)
        wins += match.winner == side
        draws += match.winner is None
        losses += match.winner == 1 - side
        forfeits += side in match.forfeits
        errors += match.errors[side]
    return Standing(version, rating, wins, draws, losses, forfeits, errors)
