"""Simultaneous movement resolution. See the "Movement" section of docs/GAME_RULES.md.

The algorithm, in short:
1. Every unit gets a target cell (its own cell for STAY, invalid or off-board moves).
2. Repeat until nothing changes: a moving unit *fails* (its target becomes its own cell) if
   - another unit has the same target                    -> "bounce"
   - its target holds a unit that is staying              -> blocked
   - its target holds a unit moving into *its* cell       -> swap
3. Whatever survives moves at once.

Failing only ever turns a mover into a stayer, never the reverse, so the loop always
terminates (at most one pass per unit) and the result does not depend on unit order.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field

from arena.engine.state import DIRECTIONS, Cell, GameState, Unit, in_bounds


@dataclass(frozen=True)
class PlayerAction:
    """What one player submits for one turn."""

    moves: Mapping[int, str] = field(default_factory=dict)  # unit id -> "N"/"S"/"E"/"W"/"STAY"
    build: bool = False


def intended_target(state: GameState, unit: Unit, actions: Mapping[int, PlayerAction]) -> Cell:
    """Where the unit wants to go. Missing/unknown/off-board moves mean staying put.

    A player's moves are only looked up for its own units, so a player can't move enemies.
    """
    action = actions.get(unit.owner)
    move = action.moves.get(unit.id, "STAY") if action is not None else "STAY"
    if not isinstance(move, str) or move not in DIRECTIONS:
        return unit.cell
    dx, dy = DIRECTIONS[move]
    x, y = unit.x + dx, unit.y + dy
    return (x, y) if in_bounds(state.config, x, y) else unit.cell


def resolve_moves(state: GameState, actions: Mapping[int, PlayerAction]) -> dict[int, Cell]:
    """Return each unit's final cell after simultaneous movement: {unit id: (x, y)}."""
    position: dict[int, Cell] = {u.id: u.cell for u in state.units}
    occupant: dict[Cell, int] = {cell: uid for uid, cell in position.items()}
    target: dict[int, Cell] = {u.id: intended_target(state, u, actions) for u in state.units}

    changed = True
    while changed:
        changed = False
        claims = Counter(target.values())  # how many units want each cell (stayers included)
        for uid, dest in target.items():
            if dest == position[uid]:
                continue  # already staying
            other = occupant.get(dest)
            bounce = claims[dest] > 1
            blocked = other is not None and target[other] == position[other]
            swap = other is not None and target[other] == position[uid]
            if bounce or blocked or swap:
                target[uid] = position[uid]
                changed = True
    return target
