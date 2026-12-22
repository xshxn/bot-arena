"""Run one match between two bots and produce a replay.

A "bot" here is anything callable as `bot(observation: dict) -> dict`. There are two kinds:
- SandboxedBot (runner/sandbox.py) runs the code in a locked-down container. Use it for any
  code you didn't write yourself, which includes everything an LLM writes.
- load_bot() imports the file into this process: faster, but the bot can do anything you can.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from arena.engine.movement import PlayerAction
from arena.engine.protocol import observation, parse_action
from arena.engine.rules import GameResult, is_over, result, step
from arena.engine.state import GameConfig, GameState, initial_state
from arena.replay import ReplayRecorder
from arena.runner.errors import BotDisqualifiedError, SandboxError
from arena.runner.sandbox import SandboxedBot

Bot = Callable[[dict[str, Any]], Any]

MAX_FAILED_TURNS = 10  # a bot forfeits on its 10th crash or timeout


@dataclass(frozen=True)
class MatchOutcome:
    result: GameResult
    errors: tuple[int, int]  # how many turns each bot failed (crash or timeout)
    last_error: tuple[str | None, str | None]  # each bot's most recent failure
    replay: dict[str, Any]


def load_bot(path: str | Path) -> Bot:
    """Import a bot file and return its `act` function. TRUSTED FILES ONLY: no sandbox."""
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
    """Play a full game.

    A bot that crashes or is too slow does nothing that turn. On its MAX_FAILED_TURNS-th
    failure, or as soon as it can't continue at all, it forfeits and the match ends.
    """
    sandboxed = [bot for bot in bots if isinstance(bot, SandboxedBot)]
    if len(sandboxed) == 2 and bots[0] is bots[1]:
        raise ValueError("a SandboxedBot can't play itself: create two, so each has a container")

    state = initial_state(config or GameConfig(), seed)
    recorder = ReplayRecorder(state, list(names))
    errors = [0, 0]
    last_error: list[str | None] = [None, None]
    forfeits: tuple[int, ...] = ()
    try:
        for bot in sandboxed:
            bot.launch()  # start both containers now, so they boot in parallel
        while not is_over(state):
            actions = {}
            for player in (0, 1):
                raw = None
                try:
                    raw = bots[player](observation(state, player))
                except SandboxError:
                    raise  # our infrastructure broke, so no result would be fair
                except Exception as error:
                    errors[player] += 1
                    last_error[player] = str(error) or type(error).__name__
                    gave_up = isinstance(error, BotDisqualifiedError)
                    if gave_up or errors[player] >= MAX_FAILED_TURNS:
                        forfeits += (player,)
                actions[player] = _only_own_units(parse_action(raw), state, player)
            if forfeits:  # checked after both moved, so neither side gets to fail first
                break
            new_state = step(state, actions)
            recorder.record(actions, new_state)
            state = new_state
    finally:
        for bot in sandboxed:
            bot.close()
    outcome = result(state, forfeits)
    return MatchOutcome(
        result=outcome,
        errors=(errors[0], errors[1]),
        last_error=(last_error[0], last_error[1]),
        replay=recorder.to_json(outcome, errors),
    )


def _only_own_units(action: PlayerAction, state: GameState, player: int) -> PlayerAction:
    """Drop moves for units the player doesn't have. The engine ignores them anyway, but
    otherwise a bot could bloat every replay with thousands of made-up ids."""
    mine = {u.id for u in state.units if u.owner == player}
    return replace(action, moves={uid: m for uid, m in action.moves.items() if uid in mine})


@dataclass(frozen=True)
class BenchmarkResult:
    """Bot A's record against bot B."""

    wins: int
    draws: int
    losses: int
    errors: int  # turns on which bot A crashed or was too slow
    forfeits: int  # games bot A lost by forfeit
    last_error: str | None  # bot A's most recent failure

    @property
    def games(self) -> int:
        return self.wins + self.draws + self.losses

    @property
    def win_rate(self) -> float:
        """Wins count 1, draws count 0.5."""
        return (self.wins + 0.5 * self.draws) / self.games if self.games else 0.0


def benchmark(
    bot_a: Bot,
    bot_b: Bot,
    seeds: Iterable[int],
    config: GameConfig | None = None,
) -> BenchmarkResult:
    """Play bot A against bot B twice per seed, once from each side, so neither bot gets
    a lucky side or a lucky energy layout."""
    wins = draws = losses = errors = forfeits = 0
    last_error = None
    for seed in seeds:
        for a_side in (0, 1):
            bots = (bot_a, bot_b) if a_side == 0 else (bot_b, bot_a)
            out = run_match(bots, seed=seed, config=config)
            errors += out.errors[a_side]
            forfeits += a_side in out.result.forfeits
            last_error = out.last_error[a_side] or last_error
            if out.result.winner is None:
                draws += 1
            elif out.result.winner == a_side:
                wins += 1
            else:
                losses += 1
    return BenchmarkResult(wins, draws, losses, errors, forfeits, last_error)
