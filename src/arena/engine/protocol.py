"""The JSON-shaped data that crosses the boundary between the engine and a bot.

Bots only ever see plain dicts/lists (never engine objects), and whatever they send back is
parsed defensively: anything malformed just means "STAY". In Phase 2 these same dicts are
sent over stdin/stdout to sandboxed bot processes. See docs/BOT_API.md.
"""

from __future__ import annotations

from typing import Any

from arena.engine.movement import PlayerAction
from arena.engine.state import DIRECTIONS, GameState, home

MAX_MOVES = 1000  # ignore absurdly large replies instead of looping over them


def observation(state: GameState, player: int) -> dict[str, Any]:
    """Everything a bot is allowed to know, as a JSON-serialisable dict."""
    cfg = state.config
    enemy = 1 - player
    return {
        "player": player,
        "turn": state.turn,
        "max_turns": cfg.max_turns,
        "width": cfg.width,
        "height": cfg.height,
        "build_cost": cfg.build_cost,
        "max_units": cfg.max_units,
        "my_energy": state.energy[player],
        "enemy_energy": state.energy[enemy],
        "my_home": list(home(cfg, player)),
        "enemy_home": list(home(cfg, enemy)),
        "units": [{"id": u.id, "owner": u.owner, "x": u.x, "y": u.y} for u in state.units],
        "paint": [list(row) for row in state.paint],
        "energy_cells": sorted([x, y] for x, y in state.energy_cells),
    }


def parse_action(raw: Any) -> PlayerAction:
    """Turn whatever a bot returned into a PlayerAction. Never raises.

    Accepted shape: {"moves": {"<unit id>": "N"|"S"|"E"|"W"|"STAY", ...}, "build": true|false}
    Bad entries are dropped (=> STAY). STAY entries are dropped too, since STAY is the default:
    this keeps replays small.
    """
    if not isinstance(raw, dict):
        return PlayerAction()
    moves: dict[int, str] = {}
    raw_moves = raw.get("moves")
    if isinstance(raw_moves, dict):
        for key, move in list(raw_moves.items())[:MAX_MOVES]:
            unit_id = _to_int(key)
            valid = unit_id is not None and isinstance(move, str) and move in DIRECTIONS
            if valid and move != "STAY":
                moves[unit_id] = move
    return PlayerAction(moves=moves, build=raw.get("build") is True)


def action_to_json(action: PlayerAction) -> dict[str, Any]:
    """The inverse of parse_action (JSON object keys must be strings)."""
    return {"moves": {str(k): v for k, v in sorted(action.moves.items())}, "build": action.build}


def _to_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    # isdecimal + isascii, not isdigit: "²".isdigit() is True but int("²") raises. The length
    # cap matters too, because int() raises on strings of thousands of digits.
    if isinstance(value, str) and len(value) <= 9 and value.isascii() and value.isdecimal():
        return int(value)
    return None
