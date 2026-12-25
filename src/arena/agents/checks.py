"""Judge a bot that a model wrote: is there one in the reply, does it work, can it win?

This also runs in the browser, for the bots that visitors of the website create. So it may only use
the standard library and the engine, and both places always judge by the same rules.

"No errors" isn't enough. A bot can run perfectly and still do nothing useful, for example by
working out a good target and then forgetting to walk towards it. So it also has to win.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Sequence
from statistics import fmean
from typing import NamedTuple

from arena.match import MatchOutcome

MAX_CODE_CHARS = 50_000
SEEDS = (1, 2)  # each is played from both sides, so this makes 4 matches
WINS_NEEDED = 3

# ``` or ```python on a line of its own, up to the next ``` on a line of its own.
CODE_BLOCK = re.compile(r"^[ \t]*```[^\n`]*\n(.*?)^[ \t]*```[ \t]*$", re.DOTALL | re.MULTILINE)
# Some models write their private thinking into the reply. It can contain half-finished code.
THINKING = re.compile(r"<think>.*?</think>", re.DOTALL)

# "Hypothesis:" or "Change:" at the start of a line, also as a heading or in bold.
SECTION = re.compile(
    r"^[ \t#>*_-]*(hypothesis|change)[*_ \t]*(?::[*_ \t]*|$)", re.IGNORECASE | re.MULTILINE
)


class DraftError(Exception):
    """The reply doesn't contain a usable bot. The message says why, in words for the model."""


class TrialMatch(NamedTuple):
    side: int  # which player the new bot was: 0 or 1
    outcome: MatchOutcome


def split_reply(reply: str, truncated: bool) -> tuple[str, str]:
    """The text before the first code block, and the bot's code."""
    if truncated:
        raise DraftError("your reply was cut off because it was too long; write a shorter bot")
    text = THINKING.sub("", reply.replace("\r\n", "\n"))
    blocks = list(CODE_BLOCK.finditer(text))
    if not blocks:
        raise DraftError("your reply has no complete ```python code block")
    # Told to write one block, some models still add small ones. The bot is the longest.
    return text[: blocks[0].start()], max((block[1] for block in blocks), key=len)


def split_sections(text: str) -> dict[str, str]:
    """What a model wrote under "Hypothesis:" and "Change:", as far as they are there."""
    _, *found = SECTION.split(text)  # then name, text, name, text...
    sections: dict[str, str] = {}
    for name, content in zip(found[::2], found[1::2], strict=True):
        sections.setdefault(name.lower(), content.strip())
    return sections


def check_code(code: str) -> str:
    """The code itself, if it looks like a bot. Raises ValueError if it doesn't. It is only read
    here, never run, so this is safe outside the sandbox."""
    if len(code) > MAX_CODE_CHARS:
        raise ValueError(f"the code is longer than {MAX_CODE_CHARS} characters")
    try:
        code.encode()
        tree = ast.parse(code)
    except SyntaxError as error:
        where = f"on line {error.lineno}: {error.msg}"
        raise ValueError(f"the code has a syntax error {where}") from None
    except (ValueError, RecursionError, MemoryError):  # invalid characters, absurd nesting
        raise ValueError("the code can't be read as Python") from None

    acts = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "act"]
    if not acts:
        raise ValueError("the code must define a function act(obs) at the top level")
    if not _takes_one_argument(acts[-1].args):  # the last definition is the one that counts
        raise ValueError("act must take exactly one argument, the observation")
    return code


def judge(matches: Sequence[TrialMatch]) -> str | None:
    """What is wrong with a bot that played these matches against the example bot, or None."""
    failed = [m for m in matches if m.outcome.errors[m.side]]
    if failed:
        # Failures first: a bot that crashes usually loses as well, but that isn't the cause.
        worst = max(failed, key=lambda m: m.outcome.errors[m.side])
        turns = worst.outcome.errors[worst.side]
        forfeit = " and forfeited" if worst.side in worst.outcome.result.forfeits else ""
        return (
            f"In a test match, your bot failed on {turns} turn{'s' * (turns > 1)}{forfeit}. "
            f"The last error was: {worst.outcome.last_error[worst.side]}"
        )

    wins = sum(m.outcome.result.winner == m.side for m in matches)
    if wins >= WINS_NEEDED:
        return None
    mine = fmean(m.outcome.result.scores[m.side] for m in matches)
    theirs = fmean(m.outcome.result.scores[1 - m.side] for m in matches)
    return (
        f"Your bot ran without errors, but won only {wins} of {len(matches)} test matches against "
        f"the example bot, which moves at random. So it probably doesn't do what you intended. "
        f"On average it ended with {mine:.0f} painted cells (the example bot: {theirs:.0f}) and "
        f"{fmean(_units_at_the_end(m) for m in matches):.1f} units."
    )


def _takes_one_argument(args: ast.arguments) -> bool:
    """Can it be called as act(obs)? Extra arguments are fine if they have default values."""
    positional = len(args.posonlyargs) + len(args.args)
    required = positional - len(args.defaults)
    accepts_one = positional >= 1 or args.vararg is not None
    return accepts_one and required <= 1 and None not in args.kw_defaults


def _units_at_the_end(match: TrialMatch) -> int:
    replay = match.outcome.replay
    last = replay["turns"][-1] if replay["turns"] else replay["initial"]
    return sum(owner == match.side for _, owner, _, _ in last["units"])
