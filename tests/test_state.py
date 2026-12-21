import pytest

from arena.engine.state import EMPTY, GameConfig, home, initial_state, mirror, score

CFG = GameConfig()


def test_turn_zero_basics():
    s = initial_state(CFG, seed=42)
    assert s.turn == 0
    assert s.energy == (0, 0)
    assert len(s.units) == 2 * CFG.start_units
    assert len(s.paint) == CFG.height and len(s.paint[0]) == CFG.width


def test_unit_ids_unique_sorted_and_next_id():
    s = initial_state(CFG, seed=42)
    ids = [u.id for u in s.units]
    assert ids == sorted(set(ids))
    assert s.next_unit_id == max(ids) + 1


def test_start_positions_match_rules():
    s = initial_state(CFG, seed=42)
    p0 = {u.cell for u in s.units if u.owner == 0}
    assert p0 == {(2, 2), (3, 2), (2, 3)}
    assert home(CFG, 0) in p0
    assert home(CFG, 1) in {u.cell for u in s.units if u.owner == 1}


def test_start_positions_are_mirrored():
    s = initial_state(CFG, seed=42)
    p0 = {u.cell for u in s.units if u.owner == 0}
    p1 = {u.cell for u in s.units if u.owner == 1}
    assert p1 == {mirror(CFG, x, y) for x, y in p0}


def test_start_cells_painted_rest_empty():
    s = initial_state(CFG, seed=42)
    occupied = {u.cell: u.owner for u in s.units}
    for y in range(CFG.height):
        for x in range(CFG.width):
            assert s.paint[y][x] == occupied.get((x, y), EMPTY)


def test_energy_cells_mirrored_and_free():
    s = initial_state(CFG, seed=42)
    unit_cells = {u.cell for u in s.units}
    assert len(s.energy_cells) == 2 * CFG.initial_energy_pairs
    for x, y in s.energy_cells:
        assert mirror(CFG, x, y) in s.energy_cells
        assert (x, y) not in unit_cells


def test_same_seed_same_state_different_seed_differs():
    assert initial_state(CFG, seed=7) == initial_state(CFG, seed=7)
    layouts = {initial_state(CFG, seed=s).energy_cells for s in range(10)}
    assert len(layouts) > 1  # 10 seeds all giving one layout would mean the seed is ignored


def test_score_counts_starting_cells():
    assert score(initial_state(CFG, seed=1)) == (3, 3)


def test_state_is_immutable():
    s = initial_state(CFG, seed=1)
    with pytest.raises(AttributeError):
        s.turn = 5  # type: ignore[misc]


def test_config_rejects_tiny_board():
    with pytest.raises(ValueError):
        GameConfig(width=3, height=3)
