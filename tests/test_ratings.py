import math
import random
from itertools import combinations

import pytest

from arena.engine.state import GameConfig
from arena.match import run_match
from arena.tournament.ratings import leaderboard, rate
from arena.tournament.store import MatchRecord, Rating, Store


def game(a, b, winner, seed=0, scores=(10, 5)):
    """A finished match between versions a and b. winner is 0 (a), 1 (b) or None (draw)."""
    return MatchRecord(
        id=0,
        season=1,
        versions=(a, b),
        seed=seed,
        config=GameConfig(),
        turns=300,
        scores=scores,
        winner=winner,
        forfeits=(),
        errors=(0, 0),
        last_error=(None, None),
        has_replay=False,
    )


def test_no_matches_no_ratings():
    assert rate([]) == {}
    assert leaderboard({}) == []


@pytest.mark.parametrize("winner", [0, 1])
def test_winning_raises_skill_on_either_side(winner):
    r = rate([game(1, 2, winner)])
    won, lost = (1, 2) if winner == 0 else (2, 1)
    assert r[won].mu > 25 > r[lost].mu
    assert [version for version, _ in leaderboard(r)] == [won, lost]


def test_a_draw_between_equals_changes_only_the_uncertainty():
    before = rate([game(1, 2, None)])
    after = rate([game(1, 2, None, seed=s) for s in range(10)])
    assert before[1].mu == pytest.approx(25) and after[1].mu == pytest.approx(25)
    assert after[1].sigma < before[1].sigma < 25 / 3


def test_the_size_of_a_win_does_not_matter():
    close = rate([game(1, 2, 0, scores=(289, 287))])
    crushing = rate([game(1, 2, 0, scores=(576, 0))])
    assert close == crushing


def test_games_are_counted():
    r = rate([game(1, 2, 0), game(1, 3, 0), game(3, 1, None)])
    assert {version: rating.games for version, rating in r.items()} == {1: 3, 2: 1, 3: 2}


def test_beating_a_strong_bot_is_worth_more_than_beating_a_weak_one():
    # 1 beats 2 again and again. Then 3 beats the strong one and 4 beats the weak one.
    history = [game(1, 2, 0, seed=s) for s in range(20)]
    r = rate([*history, game(3, 1, 0), game(4, 2, 0)])
    assert r[3].games == r[4].games == 1  # same win rate too: 100%
    assert r[3].mu > r[4].mu


def test_one_lucky_win_does_not_reach_the_top():
    # Version 1 wins 30 of 50 against version 2. Version 3 has played once, and beat 1.
    history = [game(1, 2, 0 if s % 5 < 3 else 1, seed=s) for s in range(50)]
    r = rate([*history, game(3, 1, 0)])
    assert r[3].mu > r[1].mu  # by skill estimate alone, 3 would lead
    assert leaderboard(r)[0][0] == 1  # but nobody can be sure yet


def test_the_order_matches_finished_in_does_not_matter():
    rng = random.Random(1)
    season = [
        game(a, b, rng.choice([0, 1, None]), seed=s)
        for a, b in combinations(range(5), 2)
        for s in range(4)
    ]
    shuffled = season[:]
    rng.shuffle(shuffled)
    assert shuffled != season
    assert rate(shuffled) == rate(season)


def test_the_true_ranking_is_recovered():
    """Simulated bots with known strengths: the stronger one wins more often, not always."""
    rng = random.Random(3)
    strength = {version: version * 0.8 for version in range(1, 7)}
    season = []
    for a, b in combinations(strength, 2):
        for s in range(30):
            p_a_wins = 1 / (1 + math.exp(strength[b] - strength[a]))
            season.append(game(a, b, 0 if rng.random() < p_a_wins else 1, seed=s))
    assert [version for version, _ in leaderboard(rate(season))] == [6, 5, 4, 3, 2, 1]


def test_equal_scores_are_ranked_by_id():
    same = Rating(mu=25.0, sigma=8.0, games=1)
    assert [version for version, _ in leaderboard({9: same, 4: same})] == [4, 9]


def test_ratings_from_real_matches_survive_the_database():
    def do_nothing(obs):
        return {}

    def always_east(obs):
        me = obs["player"]
        return {"moves": {str(u["id"]): "E" for u in obs["units"] if u["owner"] == me}}

    small = GameConfig(width=10, height=10, max_turns=20)
    with Store(":memory:") as store:
        mover, idler = store.add_version("mover", "m").id, store.add_version("idler", "i").id
        for seed in range(3):
            out = run_match((always_east, do_nothing), seed=seed, config=small)
            store.record_match(1, (mover, idler), out)
        calculated = rate(store.matches(1))
        store.save_ratings(1, calculated)
        assert store.ratings(1) == calculated
        assert leaderboard(store.ratings(1))[0][0] == mover
