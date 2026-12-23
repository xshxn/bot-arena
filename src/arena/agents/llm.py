"""Talk to a language model, without ever spending more than planned.

Two layers:
- a Client sends one request and returns one Reply. OpenCodeClient is the real one; tests use a
  fake, so they are free and always behave the same.
- MeteredLLM wraps a client. It checks today's spending before every request, writes every
  request to the database, and retries the failures that are worth retrying.

Everything else in the arena should use MeteredLLM, so no request can go uncounted.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import openai

from arena.tournament.store import Store

BASE_URL = "https://opencode.ai/inference/openai/v1"
TIMEOUT_SECONDS = 180.0  # models that think before answering can take minutes
MAX_OUTPUT_TOKENS = 16_000  # includes thinking; also limits what a single request can cost
DEFAULT_DAILY_LIMIT = 1.00  # US dollars
ATTEMPTS = 3
RETRY_SECONDS = 2.0  # doubles after each failure

Message = dict[str, str]  # {"role": "system" | "user" | "assistant", "content": "..."}


class LLMError(Exception):
    """The model gave no reply."""

    def __init__(self, message: str, *, retry: bool = False, charged: bool = False) -> None:
        super().__init__(message)
        self.retry = retry  # might the same request work in a moment?
        self.charged = charged  # might it have cost something anyway?


class BudgetError(LLMError):
    """Today's spending limit is reached, so the request was never sent."""


@dataclass(frozen=True)
class Reply:
    text: str
    truncated: bool  # it hit the output limit, so the end is missing
    input_tokens: int
    output_tokens: int  # includes thinking, which is billed but not shown
    cost: float | None  # US dollars; None if the service didn't say


class Client(Protocol):
    def complete(self, model: str, messages: list[Message]) -> Reply:
        """Send one request. Raises LLMError if there is no reply."""
        ...


class OpenCodeClient:
    """Any text model on OpenCode, through its OpenAI-compatible API."""

    def __init__(self, api_key: str | None = None, http_client: object | None = None) -> None:
        api_key = api_key or os.environ.get("OPENCODE_API_KEY")
        if not api_key:
            raise ValueError("OPENCODE_API_KEY isn't set (try: uv run --env-file .env arena ...)")
        self._api = openai.OpenAI(
            api_key=api_key,
            base_url=BASE_URL,
            timeout=TIMEOUT_SECONDS,
            # The library would retry without telling us, and each retry can cost money.
            max_retries=0,
            http_client=http_client,
        )

    def complete(self, model: str, messages: list[Message]) -> Reply:
        try:
            response = self._api.chat.completions.create(
                model=model, messages=messages, max_tokens=MAX_OUTPUT_TOKENS
            )
        except openai.APITimeoutError:
            # It was probably still writing, so we may pay for an answer we never saw.
            raise LLMError(f"no reply within {TIMEOUT_SECONDS:g}s", charged=True) from None
        except openai.APIConnectionError as error:
            raise LLMError(f"connection failed: {error}", retry=True, charged=True) from None
        except openai.APIStatusError as error:
            raise LLMError(
                f"HTTP {error.status_code}: {error.message}", retry=_is_temporary(error)
            ) from None
        except openai.OpenAIError as error:
            raise LLMError(f"unreadable reply: {error}", charged=True) from None

        usage = response.usage
        if not response.choices or usage is None:
            raise LLMError("the reply had no content", charged=True)
        choice = response.choices[0]
        cost = getattr(usage, "cost", None)  # OpenCode's own addition to the OpenAI format
        return Reply(
            text=choice.message.content or "",
            truncated=choice.finish_reason == "length",
            input_tokens=usage.prompt_tokens,
            output_tokens=usage.completion_tokens,
            cost=float(cost) if isinstance(cost, int | float) else None,
        )


def _is_temporary(error: openai.APIStatusError) -> bool:
    if error.status_code == 429:  # too many requests, or our monthly budget there is used up
        return "budget" not in str(error).lower()
    return error.status_code in (408, 409) or error.status_code >= 500


def daily_limit() -> float:
    """US dollars per day: ARENA_DAILY_LIMIT if it's set, or else the default."""
    chosen = os.environ.get("ARENA_DAILY_LIMIT")
    if not chosen:
        return DEFAULT_DAILY_LIMIT
    try:
        limit = float(chosen)
    except ValueError:
        limit = -1.0
    if not 0 <= limit < float("inf"):  # also refuses "nan", which would switch the limit off
        raise ValueError(f"ARENA_DAILY_LIMIT must be an amount in dollars, not {chosen!r}")
    return limit


class MeteredLLM:
    """A client that keeps count and stops at the daily limit.

    What a request costs is only known afterwards, so the last one of the day can end slightly
    above the limit. MAX_OUTPUT_TOKENS keeps that small.
    """

    def __init__(
        self,
        client: Client,
        store: Store,
        limit: float | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._store = store
        self.limit = daily_limit() if limit is None else limit
        self._sleep = sleep

    def ask(self, model: str, messages: list[Message], task: str = "") -> Reply:
        """Send a conversation and return the reply. `task` says what it's for, in the log."""
        for attempt in range(ATTEMPTS):
            try:
                return self._ask_once(model, messages, task)
            except LLMError as error:
                if not error.retry or attempt == ATTEMPTS - 1:
                    raise
                self._sleep(RETRY_SECONDS * 2**attempt)
        raise AssertionError("unreachable")

    def _ask_once(self, model: str, messages: list[Message], task: str) -> Reply:
        spent = self._store.spent_today()
        if spent >= self.limit:
            raise BudgetError(f"${spent:.2f} spent today, and the limit is ${self.limit:.2f}")
        # Logged before it's sent: if we crash halfway, the request still counts.
        call_id = self._store.start_call(model, task)
        started = time.monotonic()
        try:
            reply = self._client.complete(model, messages)
        except LLMError as error:
            seconds = time.monotonic() - started
            cost = None if error.charged else 0.0
            self._store.finish_call(call_id, seconds, cost=cost, error=str(error))
            raise
        self._store.finish_call(
            call_id,
            time.monotonic() - started,
            cost=reply.cost,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
        )
        return reply
