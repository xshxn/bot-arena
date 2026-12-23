"""Turn a model's reply into a bot, or say exactly what is wrong with it.

A model's output is never trusted: it may skip the code, add extra text, or stop halfway. So
the reply is split into its parts, and pydantic checks them. The error messages are written
for the model, which gets them back when it is asked to try again.

Nothing here runs the code. It is only read, so this is safe outside the sandbox.
"""

from __future__ import annotations

import ast
import re

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from arena.agents.llm import Reply

MAX_CODE_CHARS = 50_000
MAX_STRATEGY_CHARS = 1_000

# ``` or ```python on a line of its own, up to the next ``` on a line of its own.
CODE_BLOCK = re.compile(r"^[ \t]*```[^\n`]*\n(.*?)^[ \t]*```[ \t]*$", re.DOTALL | re.MULTILINE)
# Some models write their private thinking into the reply. It can contain half-finished code.
THINKING = re.compile(r"<think>.*?</think>", re.DOTALL)


class DraftError(Exception):
    """The reply doesn't contain a usable bot. The message says why, in words for the model."""


class BotDraft(BaseModel):
    """A bot that looks right. Whether it plays well, or at all, only a match can tell."""

    model_config = ConfigDict(frozen=True)

    strategy: str
    code: str

    @field_validator("strategy")
    @classmethod
    def _tidy_strategy(cls, text: str) -> str:
        # Only a note for us, so a missing or overlong one isn't worth paying for another try.
        return text.encode("utf-8", "replace").decode().strip()[:MAX_STRATEGY_CHARS]

    @field_validator("code")
    @classmethod
    def _check_code(cls, code: str) -> str:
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


def _takes_one_argument(args: ast.arguments) -> bool:
    """Can it be called as act(obs)? Extra arguments are fine if they have default values."""
    positional = len(args.posonlyargs) + len(args.args)
    required = positional - len(args.defaults)
    accepts_one = positional >= 1 or args.vararg is not None
    return accepts_one and required <= 1 and None not in args.kw_defaults


def read_draft(reply: Reply) -> BotDraft:
    """Find the bot in a reply and check it. Raises DraftError if there is no usable one."""
    if reply.truncated:
        raise DraftError("your reply was cut off because it was too long; write a shorter bot")
    text = THINKING.sub("", reply.text.replace("\r\n", "\n"))
    blocks = list(CODE_BLOCK.finditer(text))
    if not blocks:
        raise DraftError("your reply has no complete ```python code block")
    # Told to write one block, some models still add small ones. The bot is the longest.
    bot = max(blocks, key=lambda block: len(block[1]))
    try:
        return BotDraft(strategy=text[: blocks[0].start()], code=bot[1])
    except ValidationError as error:
        problems = [str(e["ctx"]["error"]) if "ctx" in e else e["msg"] for e in error.errors()]
        raise DraftError("; ".join(problems)) from None
