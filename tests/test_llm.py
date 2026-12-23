"""No test here uses the network or costs anything."""

import json
import sqlite3

import httpx2 as httpx
import pytest

from arena import cli
from arena.agents import llm
from arena.agents.llm import (
    ATTEMPTS,
    BudgetError,
    LLMError,
    MeteredLLM,
    OpenCodeClient,
    Reply,
    daily_limit,
)
from arena.tournament.store import MIGRATIONS, UNKNOWN_COST, Store

HELLO = [{"role": "user", "content": "hello"}]


def reply(cost=0.01, text="hi"):
    return Reply(text=text, truncated=False, input_tokens=10, output_tokens=5, cost=cost)


class FakeClient:
    """Gives the prepared answers in order. An answer that is an exception is raised."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def complete(self, model, messages):
        self.requests.append((model, messages))
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer


@pytest.fixture
def store():
    with Store(":memory:") as s:
        yield s


def metered(store, *answers, limit=1.0):
    waits = []
    ai = MeteredLLM(FakeClient(*answers), store, limit, sleep=waits.append)
    return ai, ai._client.requests, waits


# --- counting and the daily limit -----------------------------------------------------------


def test_a_reply_is_returned_and_logged(store):
    ai, requests, _ = metered(store, reply(cost=0.02))
    assert ai.ask("model-x", HELLO, task="greeting").text == "hi"
    assert requests == [("model-x", HELLO)]
    (call,) = store.calls()
    assert (call.model, call.task, call.status, call.error) == ("model-x", "greeting", "ok", None)
    assert (call.input_tokens, call.output_tokens, call.cost) == (10, 5, 0.02)
    assert call.seconds >= 0
    assert store.spent_today() == pytest.approx(0.02)


def test_nothing_is_sent_once_the_limit_is_reached(store):
    ai, requests, _ = metered(store, reply(cost=0.6), reply(cost=0.6), reply(), limit=1.0)
    ai.ask("m", HELLO)
    ai.ask("m", HELLO)  # allowed: only 0.60 was spent before it
    with pytest.raises(BudgetError, match=r"\$1.20 spent today"):
        ai.ask("m", HELLO)
    assert len(requests) == 2
    assert len(store.calls()) == 2


def test_a_limit_of_zero_blocks_everything(store):
    ai, requests, _ = metered(store, reply(), limit=0)
    with pytest.raises(BudgetError):
        ai.ask("m", HELLO)
    assert requests == []


def test_only_today_counts(store):
    ai, _, _ = metered(store, reply(cost=5.0), reply(cost=0.1))
    ai.ask("m", HELLO)
    store._db.execute("UPDATE llm_calls SET called_at = datetime('now', '-1 day')")
    assert store.spent_today() == 0
    ai.ask("m", HELLO)
    assert store.spent_today() == pytest.approx(0.1)


def test_an_unknown_cost_is_not_free(store):
    ai, _, _ = metered(store, reply(cost=None))
    ai.ask("m", HELLO)
    assert store.calls()[0].cost is None
    assert store.spent_today() == UNKNOWN_COST


def test_a_crash_in_the_middle_of_a_request_still_counts(store):
    ai, _, _ = metered(store, KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        ai.ask("m", HELLO)
    assert store.calls()[0].status == "started"
    assert store.spent_today() == UNKNOWN_COST


# --- failures and retries -------------------------------------------------------------------


def test_temporary_failures_are_retried_and_each_one_is_logged(store):
    busy = LLMError("busy", retry=True)
    ai, requests, waits = metered(store, busy, busy, reply())
    assert ai.ask("m", HELLO).text == "hi"
    assert len(requests) == 3
    assert waits == [2.0, 4.0]
    assert [c.status for c in store.calls()] == ["failed", "failed", "ok"]


def test_it_gives_up_eventually(store):
    ai, requests, _ = metered(store, *[LLMError("busy", retry=True)] * 10)
    with pytest.raises(LLMError, match="busy"):
        ai.ask("m", HELLO)
    assert len(requests) == ATTEMPTS


def test_other_failures_are_not_retried(store):
    ai, requests, _ = metered(store, LLMError("bad key"), reply())
    with pytest.raises(LLMError, match="bad key"):
        ai.ask("m", HELLO)
    assert len(requests) == 1
    assert store.calls()[0].error == "bad key"
    assert store.spent_today() == 0  # refused, so not charged


def test_retries_stop_at_the_limit_too(store):
    lost = LLMError("connection lost", retry=True, charged=True)
    ai, requests, _ = metered(store, lost, lost, lost, limit=UNKNOWN_COST)
    with pytest.raises(BudgetError):
        ai.ask("m", HELLO)
    assert len(requests) == 1


# --- the real client, talking to a fake server ----------------------------------------------


def client(handler):
    return OpenCodeClient("test-key", httpx.Client(transport=httpx.MockTransport(handler)))


def chunk(content=None, finish=None, usage=None):
    delta = {"role": "assistant", "content": content}
    choices = [] if usage else [{"index": 0, "delta": delta, "finish_reason": finish}]
    body = {"id": "1", "object": "chat.completion.chunk", "created": 0, "model": "m"}
    return f"data: {json.dumps(body | {'choices': choices, 'usage': usage})}\n\n".encode()


def usage(**extra):
    return {"prompt_tokens": 1200, "completion_tokens": 300, "total_tokens": 1500, **extra}


def answer(*chunks):
    """A streamed reply. A chunk that is an exception breaks the connection at that point."""

    def stream():
        for c in chunks:
            if isinstance(c, Exception):
                raise c
            yield c

    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=stream())


END = b"data: [DONE]\n\n"


def test_the_request_and_reply_format():
    seen = []

    def server(request):
        seen.append(request)
        return answer(chunk("h"), chunk("i", "stop"), chunk(usage=usage(cost=0.00412)), END)

    assert client(server).complete("model-x", HELLO) == Reply("hi", False, 1200, 300, 0.00412)
    (request,) = seen
    assert str(request.url) == "https://opencode.ai/inference/openai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer test-key"
    body = json.loads(request.content)
    assert (body["model"], body["messages"]) == ("model-x", HELLO)
    assert body["max_tokens"] == llm.MAX_OUTPUT_TOKENS
    assert body["reasoning_effort"] == "low"
    assert body["stream"] is True  # long replies stall without it


def test_missing_cost_empty_text_and_cut_off_replies():
    r = client(lambda _: answer(chunk(None, "length"), chunk(usage=usage()), END))
    assert r.complete("m", HELLO) == Reply("", True, 1200, 300, None)


@pytest.mark.parametrize(
    ("status", "message", "retry"),
    [
        (401, "Invalid API key", False),
        (402, "Insufficient account funds", False),
        (404, "No such model", False),
        (429, "Too many requests", True),
        (429, "Policy budget exceeded", False),
        (503, "Overloaded", True),
    ],
)
def test_refused_requests(status, message, retry):
    sent = []

    def server(request):
        sent.append(request)
        return httpx.Response(status, json={"error": {"message": message}})

    with pytest.raises(LLMError, match=message) as caught:
        client(server).complete("m", HELLO)
    assert (caught.value.retry, caught.value.charged) == (retry, False)
    assert len(sent) == 1  # the library must not retry by itself


@pytest.mark.parametrize(
    ("failure", "retry"), [(httpx.ReadTimeout("slow"), False), (httpx.ConnectError("no"), True)]
)
def test_a_lost_connection_may_have_cost_something(failure, retry):
    def server(request):
        raise failure

    with pytest.raises(LLMError) as caught:
        client(server).complete("m", HELLO)
    assert (caught.value.retry, caught.value.charged) == (retry, True)


@pytest.mark.parametrize(
    ("ending", "retry"),
    [
        ([httpx.ReadTimeout("slow")], False),
        ([httpx.ReadError("lost")], True),
        ([END], True),  # it ended politely, but without saying it was finished
        ([], True),
    ],
)
def test_a_reply_that_breaks_off_is_not_used(ending, retry):
    with pytest.raises(LLMError) as caught:
        client(lambda _: answer(chunk("half a b"), *ending)).complete("m", HELLO)
    assert (caught.value.retry, caught.value.charged) == (retry, True)


def test_a_reply_that_never_ends_is_stopped(monkeypatch):
    monkeypatch.setattr(llm, "TOTAL_SECONDS", -1)
    with pytest.raises(LLMError, match="still writing") as caught:
        client(lambda _: answer(chunk("a"), chunk("b"))).complete("m", HELLO)
    assert (caught.value.retry, caught.value.charged) == (False, True)


def test_a_key_is_required(monkeypatch):
    monkeypatch.delenv("OPENCODE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENCODE_API_KEY"):
        OpenCodeClient()


# --- settings and the command ---------------------------------------------------------------


def test_daily_limit_setting(monkeypatch):
    monkeypatch.delenv("ARENA_DAILY_LIMIT", raising=False)
    assert daily_limit() == 1.0
    monkeypatch.setenv("ARENA_DAILY_LIMIT", "0.25")
    assert daily_limit() == 0.25


@pytest.mark.parametrize("value", ["lots", "-1", "nan", "inf"])
def test_a_bad_daily_limit_is_refused(monkeypatch, value):
    monkeypatch.setenv("ARENA_DAILY_LIMIT", value)
    with pytest.raises(ValueError, match="ARENA_DAILY_LIMIT"):
        daily_limit()


def test_ask_command(tmp_path, monkeypatch, capsys):
    fake = FakeClient(reply(cost=0.002, text="four"), LLMError("HTTP 401: Invalid API key"))
    monkeypatch.setattr(llm, "OpenCodeClient", lambda: fake)
    monkeypatch.delenv("ARENA_DAILY_LIMIT", raising=False)
    command = ["ask", "model-x", "2+2?", "--db", str(tmp_path / "arena.db")]
    assert cli.main(command) == 0
    printed = capsys.readouterr().out
    assert "four" in printed and "$0.0020" in printed
    assert cli.main(command) == 2
    assert "Invalid API key" in capsys.readouterr().err


def test_ask_removes_terminal_codes(tmp_path, monkeypatch, capsys):
    fake = FakeClient(reply(text="a\x1b[2Jb\r\n\tc é"), LLMError("no\x1b[2J"))
    monkeypatch.setattr(llm, "OpenCodeClient", lambda: fake)
    command = ["ask", "model-x", "hi", "--db", str(tmp_path / "arena.db")]
    cli.main(command)
    printed = capsys.readouterr().out
    assert "a[2Jb\n\tc é" in printed and "\x1b" not in printed and "\r" not in printed
    cli.main(command)
    assert "\x1b" not in capsys.readouterr().err


# --- the database change --------------------------------------------------------------------


def test_an_older_database_is_upgraded_and_keeps_its_data(tmp_path):
    path = tmp_path / "arena.db"
    db = sqlite3.connect(path)
    db.executescript(MIGRATIONS[0])
    db.execute("INSERT INTO bots (name, author) VALUES ('old', 'human')")
    db.execute("PRAGMA user_version = 1")
    db.commit()
    db.close()
    for _ in range(2):  # the second time there is nothing left to upgrade
        with Store(path) as store:
            assert store._db.execute("SELECT name FROM bots").fetchone()["name"] == "old"
            assert store.spent_today() == 0
