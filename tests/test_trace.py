"""Traces: everything a model was told, answered and paid for. The model is a fake."""

import sqlite3
from functools import partial

import pytest

from arena import cli
from arena.agents import llm as llm_module
from arena.agents import writer
from arena.agents.llm import LLMError, MeteredLLM, Reply
from arena.agents.prompt import first_messages
from arena.tournament.store import MIGRATIONS, Store, Verdict

GOOD, BAD = "def act(obs): return 2", "def act(obs): return 1"
BUSY = LLMError("HTTP 503", retry=True)


def text(code, idea="I paint."):
    return f"{idea}\n```python\n{code}\n```"


class FakeClient:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.sent = []

    def complete(self, model, messages):
        self.sent.append([dict(m) for m in messages])
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return Reply(answer, False, 100, 20, 0.001)


def only_good_passes(code):
    return None if code.strip() == GOOD else "It played badly \x1b[2J."


@pytest.fixture
def store():
    with Store(":memory:") as store:
        yield store


def write(store, *answers, name="m-1"):
    client = FakeClient(*answers)
    llm = MeteredLLM(client, store, 1.0, sleep=lambda _: None)
    return client, partial(writer.write_bot, llm, "m", name, test=only_good_passes)


def test_a_trace_holds_exactly_what_was_said(store):
    client, run = write(store, "sorry", text(BAD), text(GOOD))
    result = run()
    (trace,) = store.traces("m-1")
    assert (trace.id, trace.parent_id, trace.version_id) == (result.trace_id, None, None)
    assert [t.number for t in trace.tries] == [1, 2, 3]
    assert [t.passed for t in trace.tries] == [False, False, True]
    assert [t.problem for t in trace.tries] == [t.problem for t in result.tries]
    for attempt, sent, reply in zip(
        trace.tries, client.sent, ["sorry", text(BAD), text(GOOD)], strict=True
    ):
        (call,) = attempt.calls
        assert store.conversation(call.id) == (sent, reply)
    assert client.sent[0] == first_messages()

    version = store.add_version("m-1", GOOD, author="m")
    store.finish_trace(trace.id, version.id)
    assert store.traces("m-1")[0].version_id == version.id


def test_repeated_requests_belong_to_the_same_try(store):
    _, run = write(store, BUSY, text(GOOD))
    run()
    ((attempt,),) = (trace.tries for trace in store.traces("m-1"))
    assert [c.status for c in attempt.calls] == ["failed", "ok"]
    messages, reply = store.conversation(attempt.calls[0].id)
    assert messages == first_messages() and reply is None  # we know what was asked, at least


@pytest.mark.parametrize("trouble", [LLMError("bad key"), KeyboardInterrupt()])
def test_a_trace_survives_being_stopped(store, trouble):
    _, run = write(store, text(BAD), trouble)
    with pytest.raises(type(trouble)):
        run()
    (trace,) = store.traces("m-1")
    assert [t.passed for t in trace.tries] == [False, None]


def test_odd_characters_can_be_saved(store):
    odd = "\ud800 \x00 \u4f60"
    _, run = write(store, odd, text(GOOD))
    run()
    first, second = store.traces("m-1")[0].tries
    assert store.conversation(first.calls[0].id)[1] == odd
    store.finish_try(1, odd)
    assert "\u4f60" in store.traces("m-1")[0].tries[0].problem


def test_requests_from_before_there_were_traces(tmp_path):
    path = tmp_path / "arena.db"
    db = sqlite3.connect(path)
    for migration in MIGRATIONS[:4]:
        db.executescript(migration)
    db.execute("INSERT INTO llm_calls (model, task, status) VALUES ('m', 'write m-1', 'ok')")
    db.execute("PRAGMA user_version = 4")
    db.commit()
    db.close()
    with Store(path) as store:
        assert store.calls()[0].task == "write m-1"
        assert store.conversation(1) == ([], None)
        assert store.traces("m-1") == []


# --- the command ----------------------------------------------------------------------------


@pytest.fixture
def arena(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ARENA_DAILY_LIMIT", raising=False)
    monkeypatch.setattr(llm_module.time, "sleep", lambda _: None)
    monkeypatch.setattr(writer, "write_bot", partial(writer.write_bot, test=only_good_passes))

    def run(*command, replies=()):
        monkeypatch.setattr(llm_module, "OpenCodeClient", lambda: FakeClient(*replies))
        code = cli.main([*command, "--db", str(tmp_path / "arena.db")])
        return code, *capsys.readouterr()

    run.db = tmp_path / "arena.db"
    return run


def test_explaining_a_new_bot(arena):
    arena("write", "m", replies=[text(BAD), text(GOOD, "Hide\x1b[2J this.")])
    code, out, _ = arena("trace", "m-1@1")
    assert code == 0
    assert "trace 1: new bot -> v1, saved (2 tries, $0.002000)" in out
    assert "m: 100 tokens in, 20 out, $0.001000" in out
    assert "refused: It played badly" in out and "passed" in out
    assert "Hide[2J this." in out and "\x1b" not in out
    assert GOOD not in out and "add --full" in out

    code, full, _ = arena("trace", "m-1@1", "--full")
    assert code == 0 and "\x1b" not in full
    assert BAD in full and GOOD in full
    task = first_messages()[1]["content"].splitlines()[-1]
    assert full.count(task) == 1  # the second try doesn't repeat the whole conversation


def test_listing_changes_and_failures(arena):
    arena("write", "m", replies=[text(GOOD)])
    arena("write", "m", replies=["no"] * writer.MAX_TRIES)
    with Store(arena.db) as store:
        v1 = store.current("m-1")
        for number, accepted in ((2, True), (3, False), (4, None)):
            trace = store.start_trace("m-1", v1.id)
            new = store.add_version("m-1", f"code {number}", "m", v1.id)
            store.finish_trace(trace, new.id)
            if accepted is not None:
                store.save_verdict(new.id, Verdict(accepted, "won some", 1, 2, 3, 4, 5))
        store.start_trace("m-1", v1.id)
    code, out, _ = arena("trace", "m-1")
    assert code == 0
    for line in ("v1 -> v2, kept", "v1 -> v3, rejected", "v1 -> v4, not judged yet"):
        assert line in out
    assert "v1, stopped before it was finished" in out
    assert "KEPT: it won some" in arena("trace", "m-1@2")[1]

    # m-2 never became a bot, but it can still be looked up.
    assert "new bot, no try gave a working bot (4 tries" in arena("trace", "m-2")[1]
    assert "=== try 4 ===" in arena("trace", "m-2", "--id", "2")[1]


def test_a_request_without_an_answer_is_explained(arena):
    arena("write", "m", replies=[BUSY, LLMError("silent for 90s", charged=True)])
    _, out, _ = arena("trace", "m-1", "--id", "1", "--full")
    assert "request failed: HTTP 503 ($0.000000)" in out
    assert "request failed: silent for 90s (unknown cost)" in out
    assert "$0.000000 + 1 of unknown cost" in out
    assert "(none)" in out and "not tested" in out


def test_what_cannot_be_shown(arena):
    with Store(arena.db) as store:
        store.add_version("old", "x", author="m")
    assert "no traces of 'old'" in arena("trace", "old@1")[2]
    arena("write", "m", replies=[text(GOOD)])
    assert "no version '9'" in arena("trace", "m-1@9")[2]
    assert "no trace 7" in arena("trace", "m-1", "--id", "7")[2]
