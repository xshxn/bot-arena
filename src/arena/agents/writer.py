"""The agent that writes and improves bots: ask, test, explain what went wrong, ask again.

The model never sees the arena's code and can't run anything itself. All it gets is the
conversation, which grows with each try: its own reply, then what we found wrong with it.

Every step is saved as it happens (see traces in tournament/store.py), so it's always possible
to look up what the model was told, what it answered and why that was refused.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from arena.agents.draft import Draft, DraftError, read_draft, read_revision
from arena.agents.llm import Message, MeteredLLM, Reply
from arena.agents.prompt import first_messages, revision_messages
from arena.agents.study import Study
from arena.agents.trial import try_out
from arena.tournament.store import BotVersion, Verdict

MAX_TRIES = 4


@dataclass(frozen=True)
class Try:
    reply: Reply
    draft: Draft | None  # None if the reply had no usable bot in it
    problem: str | None  # None if the bot passed


@dataclass(frozen=True)
class WriteResult:
    trace_id: int
    tries: tuple[Try, ...]

    @property
    def bot(self) -> Draft | None:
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
    and the trace. If you save the bot, connect them with store.finish_trace().

    Raises LLMError if the model can't be reached or the budget is used up, and SandboxError if
    Docker fails: neither is the bot's fault, so neither should use up a try.
    """
    return _ask_until_it_works(
        llm,
        model,
        first_messages(),
        read_draft,
        test,
        task=f"write {name}",
        bot=name,
        parent_id=None,
        max_tries=max_tries,
        on_try=on_try,
    )


def revise_bot(
    llm: MeteredLLM,
    bot: BotVersion,
    study: Study,
    history: Sequence[BotVersion],
    verdicts: Mapping[int, Verdict],
    max_tries: int = MAX_TRIES,
    test: Callable[[str], str | None] = try_out,
    on_try: Callable[[int, Try], None] = lambda number, attempt: None,
) -> WriteResult:
    """Have a bot's own model improve it, using a study of its last season and its notes on earlier
    versions. Raises the same errors as write_bot.

    The result works and beats the example bot. Whether it is better than `bot` is for
    tournament/gate.py to find out.
    """
    if not study.losses:
        raise ValueError(f"{bot.bot} v{bot.number} has no losses to learn from")
    known = {version.code.strip(): version.number for version in [*history, bot]}

    def read_new_version(reply: Reply) -> Draft:
        draft = read_revision(reply)
        if number := known.get(draft.code.strip()):
            raise DraftError(f"your code is exactly the same as v{number}, so nothing would change")
        return draft

    messages = revision_messages(bot, study, history, verdicts)
    return _ask_until_it_works(
        llm,
        bot.author,
        messages,
        read_new_version,
        test,
        task=f"revise {bot.bot} v{bot.number}",
        bot=bot.bot,
        parent_id=bot.id,
        max_tries=max_tries,
        on_try=on_try,
    )


def _ask_until_it_works(
    llm: MeteredLLM,
    model: str,
    messages: list[Message],
    read: Callable[[Reply], Draft],
    test: Callable[[str], str | None],
    task: str,
    bot: str,
    parent_id: int | None,
    max_tries: int,
    on_try: Callable[[int, Try], None],
) -> WriteResult:
    if max_tries < 1:
        raise ValueError("max_tries must be at least 1")
    trace_id = llm.store.start_trace(bot, parent_id)
    tries: list[Try] = []
    for number in range(1, max_tries + 1):
        try_id = llm.store.start_try(trace_id, number)
        reply = llm.ask(model, messages, f"{task}, try {number}", try_id)
        attempt = _check(reply, read, test)
        llm.store.finish_try(try_id, attempt.problem)
        tries.append(attempt)
        on_try(number, attempt)
        if attempt.problem is None:
            break
        messages = messages + _feedback(attempt)
    return WriteResult(trace_id, tuple(tries))


def _check(reply: Reply, read: Callable[[Reply], Draft], test: Callable[[str], str | None]) -> Try:
    """The cheap check comes first: only code that looks right is worth starting matches for."""
    try:
        draft = read(reply)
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
            "as before, with the complete bot in one code block.",
        },
    ]
