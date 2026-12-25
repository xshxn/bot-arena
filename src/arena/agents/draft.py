"""Turn a model's reply into a bot, or say exactly what is wrong with it.

A model's output is never trusted: it may skip the code, add extra text, or stop halfway. So
the reply is split into its parts, and pydantic checks them. The error messages are written
for the model, which gets them back when it is asked to try again.

Nothing here runs the code. It is only read, so this is safe outside the sandbox.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from arena.agents.checks import DraftError, check_code, split_reply
from arena.agents.llm import Reply

MAX_STRATEGY_CHARS = 1_000
MAX_NOTE_CHARS = 600

# "Hypothesis:" or "Change:" at the start of a line, also as a heading or in bold.
SECTION = re.compile(
    r"^[ \t#>*_-]*(hypothesis|change)[*_ \t]*(?::[*_ \t]*|$)", re.IGNORECASE | re.MULTILINE
)


class Draft(BaseModel):
    """Code that looks right. Whether it plays well, or at all, only a match can tell."""

    model_config = ConfigDict(frozen=True)

    code: str

    @property
    def notes(self) -> str:
        """What the model said about this version, to be saved with it."""
        raise NotImplementedError

    @field_validator("code")
    @classmethod
    def _check_code(cls, code: str) -> str:
        return check_code(code)


class BotDraft(Draft):
    """A new bot."""

    strategy: str

    @field_validator("strategy")
    @classmethod
    def _tidy(cls, text: str) -> str:
        # Only a note for us, so a missing or overlong one isn't worth paying for another try.
        return _plain(text)[:MAX_STRATEGY_CHARS]

    @property
    def notes(self) -> str:
        return self.strategy


class RevisionDraft(Draft):
    """A new version of a bot, and the idea behind it.

    The hypothesis is required, unlike a strategy: it makes the model decide what is wrong before
    it writes code, and it is all the model will remember about this version later.
    """

    hypothesis: str
    change: str

    @field_validator("hypothesis")
    @classmethod
    def _check_hypothesis(cls, text: str) -> str:
        if not _plain(text):
            raise ValueError(
                "your reply must start with 'Hypothesis:' and why you think the bot loses"
            )
        return _plain(text)[:MAX_NOTE_CHARS]

    @field_validator("change")
    @classmethod
    def _tidy(cls, text: str) -> str:
        return _plain(text)[:MAX_NOTE_CHARS]

    @property
    def notes(self) -> str:
        return f"Hypothesis: {self.hypothesis}" + (f"\nChange: {self.change}" * bool(self.change))


def _plain(text: str) -> str:
    return text.encode("utf-8", "replace").decode().strip()


def read_draft(reply: Reply) -> BotDraft:
    """Find a new bot in a reply and check it. Raises DraftError if there is no usable one."""
    text, code = split_reply(reply.text, reply.truncated)
    with _explained():
        return BotDraft(strategy=text, code=code)


def read_revision(reply: Reply) -> RevisionDraft:
    """The same for a new version of a bot, which must come with a hypothesis."""
    text, code = split_reply(reply.text, reply.truncated)
    _, *found = SECTION.split(text)  # then name, text, name, text...
    sections: dict[str, str] = {}
    for name, content in zip(found[::2], found[1::2], strict=True):
        sections.setdefault(name.lower(), content)
    with _explained():
        return RevisionDraft(
            hypothesis=sections.get("hypothesis", ""), change=sections.get("change", ""), code=code
        )


@contextmanager
def _explained() -> Iterator[None]:
    """Turn pydantic's errors into one sentence for the model."""
    try:
        yield
    except ValidationError as error:
        problems = [str(e["ctx"]["error"]) if "ctx" in e else e["msg"] for e in error.errors()]
        raise DraftError("; ".join(problems)) from None
