import dataclasses
import random

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from arena.engine.movement import PlayerAction
from arena.engine.rules import GameOverError, is_over, result, step
from arena.engine.state import (
    DIRECTIONS,
    EMPTY,
    GameConfig,
    GameState,
    Unit,
    home,
    initial_state,
    mirror,
    score,
)

CFG = GameConfig(width=8, height=8, max_turns=50)


def make_state(
    *units: tuple[int, int, int],
    energy_cells: frozenset[tuple[int, int]] = frozenset(),
    energy: tuple[int, int] = (0, 0),
    turn: int = 1,
    config: GameConfig = CFG,
) -> GameState:
    """A state with exactly these units, given as (owner, x, y), and a blank board."""
    base = initial_state(config, seed=0)
    us = tuple(Unit(id=i, owner=o, x=x, y=y) for i, (o, x, y) in enumerate(units))
    blank = tuple(tuple([EMPTY] * config.width) for _ in range(config.height))
    return dataclasses.replace(
        base,
        units=us,
        next_unit_id=len(us),
        paint=blank,
        energy_cells=energy_cells,
        energy=energy,
        turn=turn,
    )


def act(p0=None, p1=None, build0=False, build1=False):
    return {
        0: PlayerAction(moves=p0 or {}, build=build0),
        1: PlayerAction(moves=p1 or {}, build=build1),
    }


# --- basics -----------------------------------------------------------------------------


def test_turn_advances_and_old_state_untouched():
    s = make_state((0, 3, 3))
    s2 = step(s, act({0: "E"}))
    assert s2.turn == s.turn + 1
    assert s.units[0].cell == (3, 3)  # the old state did not change
    assert s2.units[0].cell == (4, 3)


def test_moving_paints_destination():
    s = make_state((0, 3, 3))
    s2 = step(s, act({0: "E"}))
    assert s2.paint[3][4] == 0


def test_painting_overwrites_enemy():
    s = make_state((0, 3, 3))
    grid = [list(r) for r in s.paint]
    grid[3][4] = 1
    s = dataclasses.replace(s, paint=tuple(tuple(r) for r in grid))
    assert step(s, act({0: "E"})).paint[3][4] == 0


def test_staying_unit_still_paints():
    s = make_state((1, 3, 3))  # blank board: the unit's own cell isn't painted yet
    assert step(s, act()).paint[3][3] == 1


# --- energy -----------------------------------------------------------------------------


def test_collect_energy_by_moving_onto_it():
    s = make_state((0, 3, 3), energy_cells=frozenset({(4, 3)}))
    s2 = step(s, act({0: "E"}))
    assert s2.energy == (1, 0)
    assert (4, 3) not in s2.energy_cells


def test_collect_energy_by_standing_on_it():
    s = make_state((1, 3, 3), energy_cells=frozenset({(3, 3)}))
    assert step(s, act()).energy == (0, 1)


def test_energy_spawns_on_multiple_of_energy_every():
    s = make_state((0, 3, 3), turn=CFG.energy_every - 1)
    s2 = step(s, act())
    assert s2.turn == CFG.energy_every
    assert len(s2.energy_cells) == 2
    for x, y in s2.energy_cells:
        assert mirror(CFG, x, y) in s2.energy_cells
        assert (x, y) != (3, 3)  # never on a unit


def test_no_energy_spawn_between_multiples():
    s = make_state((0, 3, 3), turn=1)
    assert step(s, act()).energy_cells == frozenset()


def test_no_energy_spawn_when_at_cap():
    full = frozenset((i % CFG.width, i // CFG.width) for i in range(CFG.max_energy_cells))
    s = make_state((0, 3, 3), energy_cells=full, turn=CFG.energy_every - 1)
    assert step(s, act()).energy_cells == full


# --- building ---------------------------------------------------------------------------


def test_build_success():
    s = make_state((0, 5, 5), energy=(CFG.build_cost, 0))
    s2 = step(s, act(build0=True))
    new = s2.units[-1]
    assert (new.id, new.owner, new.cell) == (1, 0, home(CFG, 0))
    assert s2.next_unit_id == 2
    assert s2.energy == (0, 0)
    hx, hy = home(CFG, 0)
    assert s2.paint[hy][hx] == 0


def test_player_one_builds_on_its_own_home():
    s = make_state((1, 3, 3), energy=(0, CFG.build_cost))
    new = step(s, act(build1=True)).units[-1]
    assert (new.owner, new.cell) == (1, home(CFG, 1))


def test_build_fails_without_energy():
    s = make_state((0, 5, 5), energy=(CFG.build_cost - 1, 0))
    s2 = step(s, act(build0=True))
    assert len(s2.units) == 1
    assert s2.energy == (CFG.build_cost - 1, 0)  # nothing spent


def test_build_fails_when_home_occupied():
    hx, hy = home(CFG, 0)
    s = make_state((1, hx, hy), energy=(CFG.build_cost, 0))  # an enemy sits on our home
    s2 = step(s, act(build0=True))
    assert len(s2.units) == 1
    assert s2.energy == (CFG.build_cost, 0)


def test_build_fails_at_unit_cap():
    cfg = dataclasses.replace(CFG, max_units=2)
    s = make_state((0, 5, 5), (0, 6, 6), energy=(cfg.build_cost, 0), config=cfg)
    assert len(step(s, act(build0=True)).units) == 2


def test_build_not_requested_means_no_build():
    s = make_state((0, 5, 5), energy=(CFG.build_cost, 0))
    assert len(step(s, act()).units) == 1


# --- end of game ------------------------------------------------------------------------


def test_game_over_and_result():
    s = make_state((0, 3, 3), turn=CFG.max_turns - 1)
    s2 = step(s, act())
    assert is_over(s2)
    assert result(s2).scores == (1, 0)
    assert result(s2).winner == 0
    with pytest.raises(GameOverError):
        step(s2, act())


def test_draw_has_no_winner():
    assert result(initial_state(CFG, seed=0)).winner is None  # 3 cells each at the start


# --- whole games (property tests) -------------------------------------------------------


def random_actions(state: GameState, rng: random.Random) -> dict[int, PlayerAction]:
    names = list(DIRECTIONS)
    return {
        p: PlayerAction(
            moves={u.id: rng.choice(names) for u in state.units if u.owner == p},
            build=rng.random() < 0.3,
        )
        for p in (0, 1)
    }


def play(seed: int, action_seed: int) -> list[GameState]:
    rng = random.Random(action_seed)
    states = [initial_state(CFG, seed)]
    while not is_over(states[-1]):
        states.append(step(states[-1], random_actions(states[-1], rng)))
    return states


@settings(max_examples=25, deadline=None)
@given(st.integers(0, 10_000), st.integers(0, 10_000))
def test_random_games_keep_invariants(seed, action_seed):
    for s in play(seed, action_seed):
        cells = [u.cell for u in s.units]
        assert len(cells) == len(set(cells)), "two units share a cell"
        for p in (0, 1):
            assert sum(1 for u in s.units if u.owner == p) <= CFG.max_units
            assert s.energy[p] >= 0
        assert len(s.energy_cells) <= CFG.max_energy_cells
        assert sum(score(s)) <= CFG.width * CFG.height
        assert [u.id for u in s.units] == sorted(u.id for u in s.units)
        for u in s.units:  # every unit stands on its own color
            assert s.paint[u.y][u.x] == u.owner


@settings(max_examples=10, deadline=None)
@given(st.integers(0, 10_000), st.integers(0, 10_000))
def test_same_inputs_same_game(seed, action_seed):
    assert play(seed, action_seed) == play(seed, action_seed)
