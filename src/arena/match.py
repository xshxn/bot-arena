"""Run one match between two bots and produce a replay.

A "bot" here is any function `act(observation: dict) -> dict`. For now bots run in this same
Python process, so only run bot files you trust. Phase 2 moves every bot into a sandboxed
Docker container and talks to it over stdin/stdout using the same dicts.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from arena.engine.protocol import observation, parse_action
from arena.engine.rules import GameResult, is_over, result, step
from arena.engine.state import GameConfig, initial_state
from arena.replay import ReplayRecorder

Bot = Callable[[dict[str, Any]], Any]


@dataclass(frozen=True)
class MatchOutcome:
    result: GameResult
    errors: tuple[int, int]  # how many turns each bot crashed on
    replay: dict[str, Any]


def load_bot(path: str | Path) -> Bot:
    """Import a bot file and return its `act` function. TRUSTED FILES ONLY (no sandbox yet)."""
    path = Path(path)
    spec = importlib.util.spec_from_file_location(f"bot_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load bot from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    act = getattr(module, "act", None)
    if not callable(act):
        raise ValueError(f"{path} must define a function act(observation) -> dict")
    return act


def run_match(
    bots: tuple[Bot, Bot],
    names: tuple[str, str] = ("player0", "player1"),
    seed: int = 0,
    config: GameConfig | None = None,
) -> MatchOutcome:
    """Play a full game. A bot that raises an exception just does nothing that turn."""
    state = initial_state(config or GameConfig(), seed)
    recorder = ReplayRecorder(state, list(names))
    errors = [0, 0]
    while not is_over(state):
        actions = {}
        for player in (0, 1):
            try:
                raw = bots[player](observation(state, player))
            except Exception:
                raw = None
                errors[player] += 1
            actions[player] = parse_action(raw)
        new_state = step(state, actions)
        recorder.record(actions, new_state)
        state = new_state
    outcome = result(state)
    return MatchOutcome(
        result=outcome,
        errors=(errors[0], errors[1]),
        replay=recorder.to_json(outcome, errors),
    )
