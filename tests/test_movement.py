import dataclasses
import random

from hypothesis import given
from hypothesis import strategies as st

from arena.engine.movement import PlayerAction, resolve_moves
from arena.engine.state import GameConfig, Unit, initial_state

CFG = GameConfig(width=8, height=8)


def make_state(*units: tuple[int, int, int]):
    """Build a state with exactly these units, given as (owner, x, y). Ids are 0, 1, 2, ..."""
    base = initial_state(CFG, seed=0)
    us = tuple(Unit(id=i, owner=o, x=x, y=y) for i, (o, x, y) in enumerate(units))
    return dataclasses.replace(base, units=us, next_unit_id=len(us))


def act(p0: dict[int, str] | None = None, p1: dict[int, str] | None = None):
    return {0: PlayerAction(moves=p0 or {}), 1: PlayerAction(moves=p1 or {})}


# --- single units -------------------------------------------------------------------


def test_each_direction():
    s = make_state((0, 3, 3))
    assert resolve_moves(s, act({0: "N"})) == {0: (3, 2)}
    assert resolve_moves(s, act({0: "S"})) == {0: (3, 4)}
    assert resolve_moves(s, act({0: "E"})) == {0: (4, 3)}
    assert resolve_moves(s, act({0: "W"})) == {0: (2, 3)}
    assert resolve_moves(s, act({0: "STAY"})) == {0: (3, 3)}


def test_off_board_stays():
    s = make_state((0, 0, 0))
    assert resolve_moves(s, act({0: "N"})) == {0: (0, 0)}
    assert resolve_moves(s, act({0: "W"})) == {0: (0, 0)}


def test_missing_unknown_or_garbage_action_stays():
    s = make_state((0, 3, 3))
    assert resolve_moves(s, act()) == {0: (3, 3)}
    assert resolve_moves(s, act({0: "JUMP"})) == {0: (3, 3)}
    assert resolve_moves(s, act({0: 42})) == {0: (3, 3)}  # type: ignore[dict-item]
    assert resolve_moves(s, {}) == {0: (3, 3)}


def test_cannot_move_enemy_units():
    s = make_state((0, 3, 3))  # unit 0 belongs to player 0
    assert resolve_moves(s, act(p1={0: "N"})) == {0: (3, 3)}


# --- interactions ---------------------------------------------------------------------


def test_same_target_both_bounce():
    s = make_state((0, 1, 3), (1, 3, 3))  # both aim at (2, 3)
    assert resolve_moves(s, act({0: "E"}, {1: "W"})) == {0: (1, 3), 1: (3, 3)}


def test_same_target_own_units_bounce_too():
    s = make_state((0, 1, 3), (0, 3, 3))
    assert resolve_moves(s, act({0: "E", 1: "W"})) == {0: (1, 3), 1: (3, 3)}


def test_swap_fails():
    s = make_state((0, 2, 3), (1, 3, 3))
    assert resolve_moves(s, act({0: "E"}, {1: "W"})) == {0: (2, 3), 1: (3, 3)}


def test_moving_into_staying_unit_fails():
    s = make_state((0, 2, 3), (1, 3, 3))
    assert resolve_moves(s, act({0: "E"})) == {0: (2, 3), 1: (3, 3)}


def test_train_moves_together():
    s = make_state((0, 1, 3), (0, 2, 3), (0, 3, 3))  # three in a row, all moving east
    result = resolve_moves(s, act({0: "E", 1: "E", 2: "E"}))
    assert result == {0: (2, 3), 1: (3, 3), 2: (4, 3)}


def test_blocked_train_cascades():
    # Unit 2 is at the east edge and can't move, so the whole train fails.
    s = make_state((0, 5, 3), (0, 6, 3), (0, 7, 3))
    result = resolve_moves(s, act({0: "E", 1: "E", 2: "E"}))
    assert result == {0: (5, 3), 1: (6, 3), 2: (7, 3)}


def test_cascade_from_bounce():
    # Units 1 and 2 bounce on (4, 3); unit 0 was following unit 1, so it fails too.
    s = make_state((0, 2, 3), (0, 3, 3), (1, 5, 3))
    result = resolve_moves(s, act({0: "E", 1: "E"}, {2: "W"}))
    assert result == {0: (2, 3), 1: (3, 3), 2: (5, 3)}


def test_rotation_around_square_succeeds():
    # 2x2 square rotating clockwise: every unit moves into a cell another one vacates.
    s = make_state((0, 3, 3), (0, 4, 3), (0, 4, 4), (0, 3, 4))
    result = resolve_moves(s, act({0: "E", 1: "S", 2: "W", 3: "N"}))
    assert result == {0: (4, 3), 1: (4, 4), 2: (3, 4), 3: (3, 3)}


def test_follow_into_vacated_cell():
    s = make_state((0, 2, 3), (1, 3, 3))  # unit 1 leaves, unit 0 follows into its cell
    assert resolve_moves(s, act({0: "E"}, {1: "N"})) == {0: (3, 3), 1: (3, 2)}


# --- properties (checked on hundreds of random boards by Hypothesis) -------------------

cells = st.tuples(st.integers(0, CFG.width - 1), st.integers(0, CFG.height - 1))
moves = st.sampled_from(["N", "S", "E", "W", "STAY"])


@st.composite
def random_boards(draw):
    positions = draw(st.lists(cells, min_size=1, max_size=20, unique=True))
    owners = [draw(st.integers(0, 1)) for _ in positions]
    chosen = [draw(moves) for _ in positions]
    s = make_state(*[(o, x, y) for o, (x, y) in zip(owners, positions, strict=True)])
    actions = act(
        {i: m for i, (o, m) in enumerate(zip(owners, chosen, strict=True)) if o == 0},
        {i: m for i, (o, m) in enumerate(zip(owners, chosen, strict=True)) if o == 1},
    )
    return s, actions


@given(random_boards())
def test_never_two_units_in_one_cell(board):
    s, actions = board
    final = resolve_moves(s, actions)
    assert len(set(final.values())) == len(final)


@given(random_boards())
def test_units_move_at_most_one_step(board):
    s, actions = board
    final = resolve_moves(s, actions)
    for u in s.units:
        fx, fy = final[u.id]
        assert abs(fx - u.x) + abs(fy - u.y) <= 1


@given(random_boards(), st.randoms(use_true_random=False))
def test_result_does_not_depend_on_unit_order(board, rnd: random.Random):
    s, actions = board
    shuffled = list(s.units)
    rnd.shuffle(shuffled)
    assert resolve_moves(s, actions) == resolve_moves(
        dataclasses.replace(s, units=tuple(shuffled)), actions
    )
