from pathlib import Path

import pytest

from arena.engine.protocol import observation, parse_action
from arena.engine.rules import is_over, step
from arena.engine.state import GameConfig, initial_state
from arena.match import benchmark, load_bot, run_match

BOTS_DIR = Path(__file__).parent.parent / "bots"
GREEDY = load_bot(BOTS_DIR / "greedy_bot.py")
RANDOM = load_bot(BOTS_DIR / "random_bot.py")


def do_nothing(obs):
    return {}


# --- benchmark() itself -----------------------------------------------------------------


def test_benchmark_plays_both_sides_per_seed():
    small = GameConfig(width=8, height=8, max_turns=10)
    r = benchmark(GREEDY, do_nothing, seeds=range(3), config=small)
    assert r.games == 6
    assert r.wins == 6 and r.win_rate == 1.0


def test_benchmark_counts_draws_as_half():
    small = GameConfig(width=8, height=8, max_turns=10)
    r = benchmark(do_nothing, do_nothing, seeds=range(2), config=small)
    assert (r.wins, r.draws, r.losses) == (0, 4, 0)
    assert r.win_rate == 0.5


# --- the baseline bots ------------------------------------------------------------------


def test_greedy_beats_random_at_least_90_percent():
    r = benchmark(GREEDY, RANDOM, seeds=range(5))
    assert r.errors == 0
    assert r.win_rate >= 0.9, f"greedy only won {r.win_rate:.0%}"


@pytest.mark.parametrize("path", sorted(BOTS_DIR.glob("*.py")), ids=lambda p: p.stem)
def test_every_bot_plays_cleanly_and_repeatably(path):
    games = [run_match((load_bot(path), GREEDY), seed=4) for _ in range(2)]
    assert games[0].errors == (0, 0), games[0].last_error
    assert games[0].replay == games[1].replay
    assert games[0].result.scores[0] > 3  # it did something


def test_greedy_only_moves_its_own_units_and_never_self_bounces():
    """Play a whole game; every turn, check greedy's raw output is sensible."""
    state = initial_state(GameConfig(), seed=11)
    while not is_over(state):
        actions = {}
        for player in (0, 1):
            raw = GREEDY(observation(state, player))
            mine = {u.id: u for u in state.units if u.owner == player}
            assert all(int(uid) in mine for uid in raw["moves"]), "moved a unit it doesn't own"
            targets = []
            for uid, move in raw["moves"].items():
                u = mine[int(uid)]
                dx, dy = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}[move]
                targets.append((u.x + dx, u.y + dy))
            assert len(targets) == len(set(targets)), "two of its own units aimed at one cell"
            actions[player] = parse_action(raw)
        state = step(state, actions)
