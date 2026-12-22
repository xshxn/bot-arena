"""One full game turn: step(state, actions) -> new state. See "Turn order" in docs/GAME_RULES.md.

step() is a pure function: it never modifies the state it is given and uses no randomness
except rng_for(seed, turn). The same state and actions always produce the same next state.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from arena.engine.movement import PlayerAction, resolve_moves
from arena.engine.state import (
    PLAYERS,
    GameState,
    Unit,
    home,
    rng_for,
    score,
    spawn_energy_pair,
)


class GameOverError(Exception):
    """Raised when step() is called on a finished game."""


@dataclass(frozen=True)
class GameResult:
    scores: tuple[int, int]
    winner: int | None  # 0, 1, or None for a draw
    forfeits: tuple[int, ...] = ()  # players who were disqualified


def is_over(state: GameState) -> bool:
    return state.turn >= state.config.max_turns


def result(state: GameState, forfeits: tuple[int, ...] = ()) -> GameResult:
    """Most painted cells wins, unless someone forfeited: then the other player wins
    whatever the score. If both forfeited on the same turn, it's a draw."""
    s0, s1 = score(state)
    if forfeits:
        winner = 1 - forfeits[0] if len(forfeits) == 1 else None
    else:
        winner = 0 if s0 > s1 else 1 if s1 > s0 else None
    return GameResult(scores=(s0, s1), winner=winner, forfeits=forfeits)


def step(state: GameState, actions: Mapping[int, PlayerAction]) -> GameState:
    """Play one turn and return the new state."""
    if is_over(state):
        raise GameOverError(f"game ended at turn {state.turn}")
    cfg = state.config

    # 1. Move: everyone at once.
    final = resolve_moves(state, actions)
    units = [replace(u, x=final[u.id][0], y=final[u.id][1]) for u in state.units]

    # 2. Paint: every unit paints the cell it stands on (overwriting enemy paint).
    grid = [list(row) for row in state.paint]
    for u in units:
        grid[u.y][u.x] = u.owner

    # 3. Collect: units standing on energy pick it up.
    energy = list(state.energy)
    energy_cells = set(state.energy_cells)
    for u in units:
        if u.cell in energy_cells:
            energy_cells.remove(u.cell)
            energy[u.owner] += 1

    # 4. Build: a new unit on the player's home cell, if every condition holds.
    next_id = state.next_unit_id
    occupied = {u.cell for u in units}
    for player in PLAYERS:
        action = actions.get(player)
        if action is None or action.build is not True:
            continue
        hx, hy = home(cfg, player)
        unit_count = sum(1 for u in units if u.owner == player)
        if (
            energy[player] >= cfg.build_cost
            and unit_count < cfg.max_units
            and (hx, hy) not in occupied
        ):
            units.append(Unit(id=next_id, owner=player, x=hx, y=hy))
            next_id += 1
            occupied.add((hx, hy))
            grid[hy][hx] = player
            energy[player] -= cfg.build_cost

    # 5. Advance the turn counter.
    turn = state.turn + 1

    # 6. Spawn energy every `energy_every` turns, if the pair fits under the cap.
    new_energy_cells = frozenset(energy_cells)
    if turn % cfg.energy_every == 0 and len(new_energy_cells) + 2 <= cfg.max_energy_cells:
        new_energy_cells = spawn_energy_pair(
            cfg, rng_for(state.seed, turn), occupied, new_energy_cells
        )

    return GameState(
        config=cfg,
        seed=state.seed,
        turn=turn,
        units=tuple(units),  # still sorted by id: new units get the highest ids
        paint=tuple(tuple(row) for row in grid),
        energy_cells=new_energy_cells,
        energy=(energy[0], energy[1]),
        next_unit_id=next_id,
    )
