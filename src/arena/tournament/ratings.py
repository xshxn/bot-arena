"""Turn a season's match results into ratings.

Each bot version gets a skill estimate (mu) and an uncertainty (sigma), using the openskill
library. Beating a strong bot raises mu more than beating a weak one, which a plain win rate
can't show, and sigma shrinks with every game. Only win, draw or loss counts, not the score.

The library updates ratings one match at a time, so the order of the matches changes the
answer, even though it means nothing here: the bots don't change during a season. So we rate
the season several times in different random orders and take the average.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterable, Mapping
from statistics import fmean

from openskill.models import PlackettLuce

from arena.tournament.store import MatchRecord, Rating

PASSES = 20  # more passes: less effect of match order, but slower

# tau is how much skill may drift between games. A version's code never changes, so: not at all.
MODEL = PlackettLuce(tau=0)


def rate(matches: Iterable[MatchRecord]) -> dict[int, Rating]:
    """Rate every version that played, from scratch. Returns version id -> Rating.

    The same matches always give the same ratings, whatever order they are passed in.
    """
    # Parallel matches finish in an unpredictable order, so start from a fixed one.
    ordered = sorted(matches, key=lambda m: (m.versions, m.seed))
    games = Counter(version for m in ordered for version in m.versions)
    rng = random.Random(0)
    passes = []
    for _ in range(PASSES):
        rng.shuffle(ordered)
        passes.append(_rate_once(ordered, games))
    return {
        version: Rating(
            mu=fmean(p[version][0] for p in passes),
            sigma=fmean(p[version][1] for p in passes),
            games=count,
        )
        for version, count in sorted(games.items())
    }


def _rate_once(
    matches: Iterable[MatchRecord], versions: Iterable[int]
) -> dict[int, tuple[float, float]]:
    """One pass over the matches, in the order given. Returns version id -> (mu, sigma)."""
    ratings = {version: MODEL.rating() for version in versions}
    for match in matches:
        a, b = match.versions
        # Ranks work like finishing places: lower is better, and equal means a draw.
        ranks = [0, 0] if match.winner is None else [match.winner, 1 - match.winner]
        [[ratings[a]], [ratings[b]]] = MODEL.rate([[ratings[a]], [ratings[b]]], ranks=ranks)
    return {version: (r.mu, r.sigma) for version, r in ratings.items()}


def leaderboard(ratings: Mapping[int, Rating]) -> list[tuple[int, Rating]]:
    """(version id, rating) pairs, best first, ranked by the cautious score."""
    return sorted(ratings.items(), key=lambda item: (-item[1].score, item[0]))
