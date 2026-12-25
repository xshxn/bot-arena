"""Replay files: a full record of one match, as JSON.

A replay stores two things:
- the parsed actions of every turn, which is enough to re-simulate the whole game exactly
  (verify_replay does this to prove the replay is genuine and the engine is deterministic);
- a compact "frame" per turn (units, newly painted cells, energy), so the web viewer can
  animate the match without re-implementing the game rules in JavaScript.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

from arena.engine.movement import PlayerAction
from arena.engine.protocol import action_to_json, parse_action
from arena.engine.rules import GameResult, is_over, result, step
from arena.engine.state import EMPTY, GameConfig, GameState, initial_state

FORMAT = "territory-replay"
VERSION = 2  # 2: added result.forfeits


def frame(state: GameState, previous: GameState | None) -> dict[str, Any]:
    """What the viewer needs to draw this turn. Paint is stored as a diff against `previous`."""
    painted = [
        [x, y, value]
        for y, row in enumerate(state.paint)
        for x, value in enumerate(row)
        if value != EMPTY and (previous is None or previous.paint[y][x] != value)
    ]
    return {
        "turn": state.turn,
        "units": [[u.id, u.owner, u.x, u.y] for u in state.units],
        "painted": painted,
        "energy_cells": sorted([x, y] for x, y in state.energy_cells),
        "energy": list(state.energy),
    }


class ReplayRecorder:
    """Collects frames and actions while a match is played."""

    def __init__(self, initial: GameState, players: list[str]) -> None:
        self.initial = initial
        self.players = players
        self.turns: list[dict[str, Any]] = []
        self._last = initial

    def record(self, actions: dict[int, PlayerAction], new_state: GameState) -> None:
        entry = frame(new_state, self._last)
        entry["actions"] = [action_to_json(actions[0]), action_to_json(actions[1])]
        self.turns.append(entry)
        self._last = new_state

    def to_json(self, outcome: GameResult, errors: list[int]) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "version": VERSION,
            "config": dataclasses.asdict(self.initial.config),
            "seed": self.initial.seed,
            "players": self.players,
            "initial": frame(self.initial, None),
            "turns": self.turns,
            "result": {
                "scores": list(outcome.scores),
                "winner": outcome.winner,
                "forfeits": list(outcome.forfeits),
                "errors": errors,
            },
        }


def save(replay: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(replay, separators=(",", ":")))


def load(path: Path) -> dict[str, Any]:
    replay = json.loads(path.read_text())
    if replay.get("format") != FORMAT or replay.get("version") != VERSION:
        raise ValueError(f"{path} is not a {FORMAT} v{VERSION} file")
    return replay


def verify_replay(replay: dict[str, Any]) -> bool:
    """Re-simulate the match from its seed and recorded actions; check every frame matches.

    A forfeit itself can't be re-checked (that would mean running the bot again), but a match
    may only stop early if there was one.
    """
    state = initial_state(GameConfig(**replay["config"]), replay["seed"])
    if frame(state, None) != replay["initial"]:
        return False
    for recorded in replay["turns"]:
        if is_over(state):
            return False
        actions = {p: parse_action(recorded["actions"][p]) for p in (0, 1)}
        new_state = step(state, actions)
        expected = frame(new_state, state)
        expected["actions"] = recorded["actions"]
        if expected != recorded:
            return False
        state = new_state
    forfeits = tuple(replay["result"]["forfeits"])
    if not forfeits and not is_over(state):
        return False
    outcome = result(state, forfeits)
    return (
        list(outcome.scores) == replay["result"]["scores"]
        and outcome.winner == replay["result"]["winner"]
    )


def compact_replay(replay: dict[str, Any]) -> dict[str, Any]:
    """Only what the website needs to draw the match, in about a third of the space.

    A cell is one number, x + y * width. Paint is cell * 2 + owner, and units are flat groups of
    four: id, owner, x, y.
    """
    width = replay["config"]["width"]

    def small(frame: dict[str, Any]) -> dict[str, Any]:
        return {
            "u": [value for unit in frame["units"] for value in unit],
            "p": [(x + y * width) * 2 + owner for x, y, owner in frame["painted"]],
            "e": [x + y * width for x, y in frame["energy_cells"]],
            "n": frame["energy"],
        }

    return {
        "width": width,
        "height": replay["config"]["height"],
        "frames": [small(frame) for frame in (replay["initial"], *replay["turns"])],
    }
