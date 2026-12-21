"""Core data types for the Territory game. Everything here is immutable.

See docs/GAME_RULES.md for the rules these types describe.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

EMPTY = -1  # unpainted cell
PLAYERS = (0, 1)
DIRECTIONS: dict[str, tuple[int, int]] = {
    "N": (0, -1),
    "S": (0, 1),
    "E": (1, 0),
    "W": (-1, 0),
    "STAY": (0, 0),
}

# Player 0's starting units relative to its home; player 1 uses the mirror image.
_START_OFFSETS = ((0, 0), (1, 0), (0, 1), (1, 1))

Cell = tuple[int, int]


@dataclass(frozen=True)
class GameConfig:
    width: int = 24
    height: int = 24
    max_turns: int = 300
    start_units: int = 3
    build_cost: int = 3
    max_units: int = 12
    energy_every: int = 5
    max_energy_cells: int = 10
    initial_energy_pairs: int = 2

    def __post_init__(self) -> None:
        if self.width < 6 or self.height < 6:
            raise ValueError("board must be at least 6x6")
        if not 1 <= self.start_units <= len(_START_OFFSETS):
            raise ValueError(f"start_units must be between 1 and {len(_START_OFFSETS)}")


@dataclass(frozen=True)
class Unit:
    id: int
    owner: int  # 0 or 1
    x: int
    y: int

    @property
    def cell(self) -> Cell:
        return (self.x, self.y)


@dataclass(frozen=True)
class GameState:
    config: GameConfig
    seed: int
    turn: int
    units: tuple[Unit, ...]  # always sorted by id
    paint: tuple[tuple[int, ...], ...]  # paint[y][x] -> EMPTY, 0 or 1
    energy_cells: frozenset[Cell]
    energy: tuple[int, int]  # energy held by player 0, player 1
    next_unit_id: int


def in_bounds(config: GameConfig, x: int, y: int) -> bool:
    return 0 <= x < config.width and 0 <= y < config.height


def mirror(config: GameConfig, x: int, y: int) -> Cell:
    return config.width - 1 - x, config.height - 1 - y


def home(config: GameConfig, player: int) -> Cell:
    return (2, 2) if player == 0 else mirror(config, 2, 2)


def rng_for(seed: int, turn: int) -> random.Random:
    """A fresh, deterministic RNG for one turn. Same (seed, turn) -> same numbers.

    Deriving the RNG from (seed, turn) instead of keeping one long-lived RNG object means
    any turn can be recomputed from the state alone, which keeps step() a pure function.
    """
    return random.Random(seed * 1_000_003 + turn)


def spawn_energy_pair(
    config: GameConfig,
    rng: random.Random,
    blocked: set[Cell] | frozenset[Cell],
    energy_cells: frozenset[Cell],
) -> frozenset[Cell]:
    """Return energy_cells plus one new mirrored pair, or unchanged if no valid cell exists.

    A cell is valid if neither it nor its mirror is blocked (e.g. holds a unit) or already
    holds energy. Cells are scanned in a fixed order so the result depends only on the RNG.
    """
    taken = set(blocked) | energy_cells
    candidates = [
        (x, y)
        for y in range(config.height)
        for x in range(config.width)
        if (x, y) not in taken and mirror(config, x, y) not in taken
    ]
    if not candidates:
        return energy_cells
    x, y = rng.choice(candidates)
    return energy_cells | {(x, y), mirror(config, x, y)}


def initial_state(config: GameConfig, seed: int) -> GameState:
    """Build the turn-0 state described in GAME_RULES.md."""
    units: list[Unit] = []
    hx, hy = home(config, 0)
    for player in PLAYERS:
        for dx, dy in _START_OFFSETS[: config.start_units]:
            x, y = hx + dx, hy + dy
            if player == 1:
                x, y = mirror(config, x, y)
            units.append(Unit(id=len(units), owner=player, x=x, y=y))

    grid = [[EMPTY] * config.width for _ in range(config.height)]
    for u in units:
        grid[u.y][u.x] = u.owner

    rng = rng_for(seed, 0)
    unit_cells = {u.cell for u in units}
    energy_cells: frozenset[Cell] = frozenset()
    for _ in range(config.initial_energy_pairs):
        energy_cells = spawn_energy_pair(config, rng, unit_cells, energy_cells)

    return GameState(
        config=config,
        seed=seed,
        turn=0,
        units=tuple(units),
        paint=tuple(tuple(row) for row in grid),
        energy_cells=energy_cells,
        energy=(0, 0),
        next_unit_id=len(units),
    )


def score(state: GameState) -> tuple[int, int]:
    """Count painted cells per player -> (player0_cells, player1_cells)."""
    p0 = sum(row.count(0) for row in state.paint)
    p1 = sum(row.count(1) for row in state.paint)
    return p0, p1
