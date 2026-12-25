"""The arena inside a web page: the same engine, run by Python in the visitor's browser.

web/public/arena/worker.js calls these functions. There is no container here. The browser is the
sandbox: a bot can't leave the tab of the person who made it, and the page stops one that hangs.

Everything goes in and out as JSON text, because that is the same in Python and JavaScript.
"""

from __future__ import annotations

import json
import time
import traceback
import types
from collections.abc import Callable
from typing import Any

from arena.agents.checks import (
    SEEDS,
    DraftError,
    TrialMatch,
    check_code,
    judge,
    split_reply,
    split_sections,
)
from arena.agents.study import report
from arena.match import MatchOutcome, run_match
from arena.replay import compact_replay

# The sandbox allows 0.2 seconds. Python is slower in a browser, and phones are slower still.
TURN_SECONDS = 0.5
MAX_ACTION_CHARS = 20_000

Beat = Callable[[int, int], Any]  # which player is about to think, and on which turn


class BrokenBotError(Exception):
    """The code can't even be loaded."""


class _Bot:
    """A bot as run_match() wants it: called with an observation, it returns an action."""

    def __init__(self, code: str, player: int, beat: Beat) -> None:
        self._player = player
        self._beat = beat
        self._turn = 0
        module = types.ModuleType("bot")
        try:
            exec(compile(code, "bot.py", "exec"), module.__dict__)
            self._act = module.act
        except BaseException as error:  # including SystemExit
            raise BrokenBotError(_describe(error)) from None

    def __call__(self, observation: dict[str, Any]) -> Any:
        self._beat(self._player, self._turn)
        self._turn += 1
        # Through JSON and back, as in the sandbox: a bot gets its own copy and can only answer
        # with plain data.
        given = json.loads(json.dumps(observation))
        started = time.perf_counter()
        try:
            answer = json.dumps(self._act(given))
        except BaseException as error:
            raise RuntimeError(_describe(error)) from None
        if time.perf_counter() - started > TURN_SECONDS:
            raise TimeoutError(f"took more than {TURN_SECONDS:g} seconds for one turn")
        if len(answer) > MAX_ACTION_CHARS:
            raise ValueError("the action is far too long")
        return json.loads(answer)


def read_reply(reply: str, truncated: bool) -> str:
    """Find the bot in a model's reply: {"strategy", "code"}, or {"problem"} for the model.

    A new version of a bot also comes with a "hypothesis" and a "change". If a model forgets
    them, that isn't worth paying for another try."""
    try:
        text, code = split_reply(reply, truncated)
        parts = {"hypothesis": "", "change": "", **split_sections(text)}
        return json.dumps({"strategy": text.strip(), "code": check_code(code), **parts})
    except (DraftError, ValueError) as error:
        return json.dumps({"problem": f"There is a problem with your reply: {error}."})


def trial(code: str, example: str, beat: Beat) -> str:
    """The same test that every bot in the arena had to pass: {"problem", "wins"}. The turns count
    on from one match to the next."""
    matches: list[TrialMatch] = []
    for seed in SEEDS:
        for side in (0, 1):
            before = sum(len(m.outcome.replay["turns"]) for m in matches)
            codes = (code, example) if side == 0 else (example, code)
            try:
                outcome = _match(
                    codes, seed, lambda player, turn, before=before: beat(player, before + turn)
                )
            except BrokenBotError as error:
                problem = f"Your bot couldn't be started. The error was: {error}"
                return json.dumps({"problem": problem, "wins": 0})
            matches.append(TrialMatch(side, outcome))
    wins = sum(m.outcome.result.winner == m.side for m in matches)
    return json.dumps({"problem": judge(matches), "wins": wins})


def play(first: str, second: str, seed: int, beat: Beat, explain: bool = False) -> str:
    """One match, with its replay in the format of the website. With `explain`, also a report for
    the model on why the loser lost."""
    outcome = _match((first, second), seed, beat)
    winner = outcome.result.winner
    why = None
    if explain and winner is not None:
        why = report(outcome.replay, 1 - winner, outcome.last_error[1 - winner])
    return json.dumps(
        {
            "winner": winner,
            "scores": outcome.result.scores,
            "forfeits": outcome.result.forfeits,
            "errors": outcome.errors,
            "last_error": outcome.last_error,
            "report": why,
            "replay": compact_replay(outcome.replay),
        },
        separators=(",", ":"),
    )


def _match(codes: tuple[str, str], seed: int, beat: Beat) -> MatchOutcome:
    return run_match((_Bot(codes[0], 0, beat), _Bot(codes[1], 1, beat)), seed=seed)


def _describe(error: BaseException) -> str:
    """'ValueError: boom (bot.py line 12)', as in the sandbox."""
    lines = [f.lineno for f in traceback.extract_tb(error.__traceback__) if f.filename == "bot.py"]
    if isinstance(error, SyntaxError):
        lines = [error.lineno]
    where = f" (bot.py line {lines[-1]})" if lines else ""
    return f"{type(error).__name__}: {error}{where}"[:300]
