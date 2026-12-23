"""The agent that writes a bot: ask, test, explain what went wrong, ask again.

The model never sees the arena's code and can't run anything itself. All it gets is the
conversation, which grows with each try: its own reply, then what we found wrong with it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from arena.agents.draft import BotDraft, DraftError, read_draft
from arena.agents.llm import Message, MeteredLLM, Reply
from arena.agents.prompt import first_messages
from arena.agents.trial import try_out

MAX_TRIES = 4


@dataclass(frozen=True)
class Try:
    reply: Reply
    draft: BotDraft | None  # None if the reply had no usable bot in it
    problem: str | None  # None if the bot passed


@dataclass(frozen=True)
class WriteResult:
    tries: tuple[Try, ...]

    @property
    def bot(self) -> BotDraft | None:
        """The bot that passed, or None if every try failed."""
        last = self.tries[-1]
        return last.draft if last.problem is None else None

    @property
    def cost(self) -> float | None:
        """US dollars for all the replies, or None if the cost of one is unknown."""
        costs = [t.reply.cost for t in self.tries]
        return None if None in costs else sum(costs)


def write_bot(
    llm: MeteredLLM,
    model: str,
    name: str = "a bot",
    max_tries: int = MAX_TRIES,
    test: Callable[[str], str | None] = try_out,
    on_try: Callable[[int, Try], None] = lambda number, attempt: None,
) -> WriteResult:
    """Have a model write a bot, with up to max_tries attempts. `name` only labels the requests
    in the log.

    Raises LLMError if the model can't be reached or the budget is used up, and SandboxError if
    Docker fails: neither is the bot's fault, so neither should use up a try.
    """
    if max_tries < 1:
        raise ValueError("max_tries must be at least 1")
    messages = first_messages()
    tries: list[Try] = []
    for number in range(1, max_tries + 1):
        reply = llm.ask(model, messages, task=f"write {name}, try {number}")
        attempt = _check(reply, test)
        tries.append(attempt)
        on_try(number, attempt)
        if attempt.problem is None:
            break
        messages += _feedback(attempt)
    return WriteResult(tuple(tries))


def _check(reply: Reply, test: Callable[[str], str | None]) -> Try:
    """The cheap check comes first: only code that looks right is worth starting matches for."""
    try:
        draft = read_draft(reply)
    except DraftError as error:
        return Try(reply, None, f"There is a problem with your reply: {error}.")
    return Try(reply, draft, test(draft.code))


def _feedback(attempt: Try) -> list[Message]:
    # Some services refuse an empty message, or characters that aren't valid text.
    said = attempt.reply.text.encode("utf-8", "replace").decode().strip() or "(no answer)"
    return [
        {"role": "assistant", "content": said},
        {
            "role": "user",
            "content": f"{attempt.problem}\n\nFind the cause and fix it. Reply in the same format "
            "as before: one short paragraph, then the complete bot in one code block.",
        },
    ]
