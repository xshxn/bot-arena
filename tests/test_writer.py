"""The model is always a fake here, so these tests cost nothing."""

from functools import partial
from pathlib import Path

import pytest

from arena import cli
from arena.agents import llm, writer
from arena.agents.checks import TrialMatch, judge
from arena.agents.draft import BotDraft
from arena.agents.llm import BudgetError, LLMError, MeteredLLM, Reply
from arena.agents.prompt import first_messages, revision_messages
from arena.agents.study import Study
from arena.agents.trial import try_out
from arena.agents.writer import MAX_TRIES, revise_bot, write_bot
from arena.engine.state import GameConfig
from arena.match import load_bot, run_match
from arena.runner.errors import SandboxError
from arena.tournament.store import BotVersion, Rating, Store, Verdict

BOTS_DIR = Path(__file__).parent.parent / "bots"
SMALL = GameConfig(width=12, height=12, max_turns=60)
GREEDY = load_bot(BOTS_DIR / "greedy_bot.py")
RANDOM = load_bot(BOTS_DIR / "random_bot.py")


def do_nothing(obs):
    return {}


def crashes_from_turn_50(obs):
    if obs["turn"] >= 50:
        raise KeyError("lost")
    return GREEDY(obs)


def matches(bot, opponent=RANDOM):
    return [
        TrialMatch(side, run_match((bot, opponent) if side == 0 else (opponent, bot), config=SMALL))
        for side in (0, 1)
        for _ in range(2)
    ]


# --- judging a bot by its matches -----------------------------------------------------------


def test_a_good_bot_passes():
    assert judge(matches(GREEDY)) is None


def test_a_crash_is_reported_even_if_the_bot_was_winning():
    problem = judge(matches(crashes_from_turn_50))
    assert "failed on 10 turns and forfeited" in problem
    assert "'lost'" in problem


def test_one_failed_turn_is_enough_to_fail():
    def fails_once(obs):
        if obs["turn"] == 5:
            raise ValueError("oops")
        return GREEDY(obs)

    problem = judge(matches(fails_once))
    assert "failed on 1 turn." in problem and "oops" in problem


def test_a_bot_that_works_but_plays_badly_fails():
    problem = judge(matches(do_nothing))
    assert "without errors, but won only 0 of 4" in problem
    assert "3 painted cells" in problem and "3.0 units" in problem


def test_draws_are_not_wins():
    assert "won only 0 of 4" in judge(matches(do_nothing, opponent=do_nothing))


# --- real matches in the sandbox ------------------------------------------------------------


def test_try_out_accepts_a_good_bot():
    assert try_out((BOTS_DIR / "greedy_bot.py").read_text(), SMALL) is None


@pytest.mark.parametrize(
    ("code", "problem"),
    [
        ("import numpy\ndef act(obs): return {}", "No module named 'numpy'"),
        ("def act(obs):\n    return obs['nope']", r"KeyError: 'nope' \(bot.py line 2\)"),
        ("def act(obs): return {}", "won only 0 of 4"),
    ],
    ids=["does not load", "crashes", "does nothing"],
)
def test_try_out_explains_what_is_wrong(code, problem):
    with pytest.raises(AssertionError, match=problem):
        raise AssertionError(try_out(code, SMALL))


# --- the loop -------------------------------------------------------------------------------


def text(code, strategy="I paint."):
    return f"{strategy}\n```python\n{code}\n```"


BAD, GOOD = "def act(obs): return 1", "def act(obs): return 2"


class FakeClient:
    def __init__(self, *texts):
        self.texts = list(texts)
        self.conversations = []

    def complete(self, model, messages):
        self.conversations.append([dict(m) for m in messages])
        answer = self.texts.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Reply(answer, truncated=False, input_tokens=1, output_tokens=1, cost=0.01)


def only_good_passes(code):
    return None if code.startswith(GOOD) else "It played badly."


@pytest.fixture
def write():
    """write(*replies) runs the loop with a model that gives these replies."""
    with Store(":memory:") as store:

        def run(*texts, test=only_good_passes, limit=1.0, **options):
            client = FakeClient(*texts)
            llm = MeteredLLM(client, store, limit, sleep=lambda _: None)
            run.client = client
            return write_bot(llm, "m", test=test, **options)

        run.store = store
        yield run


def test_a_bot_that_passes_at_once_needs_one_try(write):
    result = write(text(GOOD))
    assert result.bot == BotDraft(strategy="I paint.", code=GOOD + "\n")
    assert len(result.tries) == 1
    assert write.client.conversations == [first_messages()]


def test_the_model_is_told_what_was_wrong(write):
    result = write(text(BAD), text(GOOD))
    assert result.bot.code.strip() == GOOD
    assert [t.problem for t in result.tries] == ["It played badly.", None]
    assert result.cost == pytest.approx(0.02)

    second = write.client.conversations[1]
    assert second[:2] == first_messages()  # the beginning stays the same, which is cheaper
    assert second[2] == {"role": "assistant", "content": text(BAD)}
    assert second[3]["role"] == "user"
    assert second[3]["content"].startswith("It played badly.")


def test_an_unusable_reply_is_explained_without_playing(write):
    played = []

    def test(code):
        played.append(code)

    result = write("Sorry!", "", text("def act(obs) return"), text(GOOD), test=test)
    assert [bool(t.draft) for t in result.tries] == [False, False, False, True]
    assert "no complete ```python code block" in result.tries[0].problem
    assert "syntax error on line 1" in result.tries[2].problem
    assert played == [GOOD + "\n"]
    assert write.client.conversations[2][4]["content"] == "(no answer)"


def test_it_gives_up_after_the_last_try(write):
    result = write(*[text(BAD)] * 10)
    assert result.bot is None
    assert len(result.tries) == MAX_TRIES == 4
    with pytest.raises(ValueError):
        write(max_tries=0)


def test_every_try_is_logged_and_reported(write):
    seen = []
    write(
        text(BAD),
        text(GOOD),
        name="m-1",
        on_try=lambda n, attempt: seen.append((n, attempt.problem)),
    )
    assert seen == [(1, "It played badly."), (2, None)]
    assert [c.task for c in write.store.calls()] == ["write m-1, try 1", "write m-1, try 2"]


def test_the_budget_can_stop_the_loop(write):
    with pytest.raises(BudgetError):
        write(text(BAD), text(BAD), text(GOOD), limit=0.015)
    assert len(write.client.conversations) == 2


@pytest.mark.parametrize("error", [LLMError("bad key"), SandboxError("Docker is down")])
def test_trouble_that_is_not_the_bots_fault_is_not_a_try(write, error):
    def test(code):
        raise error

    with pytest.raises(type(error)):
        if isinstance(error, LLMError):
            write(error)
        else:
            write(text(GOOD), text(GOOD), test=test)
    assert len(write.client.conversations) == 1


# --- improving a bot ------------------------------------------------------------------------

V1 = BotVersion(11, "m-1", "m", 1, "def act(obs): return 11", None, "I paint.")
V2 = BotVersion(12, "m-1", "m", 2, "def act(obs): return 12", 11, "Hypothesis: a.\nChange: b.")
IDEA = "Hypothesis: I get stuck.\nChange: I walk around."


def test_the_model_sees_its_code_its_notes_and_its_losses():
    system, user = revision_messages(
        V2, Study("OVERVIEW", ["REPORT ONE", "REPORT TWO"]), [V1, V2], {}
    )
    assert system == first_messages()[0]
    for expected in (
        "Territory — Game Rules",
        "# Your bot (v2)\n\n```python\ndef act(obs): return 12\n```",
        "- v1: I paint.\n- v2, a change to v1: Hypothesis: a. Change: b.",
        "# Your bot's last season\n\nOVERVIEW",
        "## Loss 1\n\nREPORT ONE",
        "## Loss 2\n\nREPORT TWO",
    ):
        assert expected in user["content"]
    # Only its current code is shown, never the example's or an older version's.
    assert "return 11" not in user["content"]
    assert (BOTS_DIR / "random_bot.py").read_text().strip() not in user["content"]


def test_only_the_latest_notes_are_remembered():
    history = [BotVersion(n, "m-1", "m", n, "", n - 1, f"idea {n}.") for n in range(1, 21)]
    content = revision_messages(history[-1], Study("", ["r"]), history, {})[1]["content"]
    assert "idea 12." not in content
    assert "- v13, a change to v12: idea 13." in content and "idea 20." in content


def test_the_model_learns_what_became_of_its_ideas():
    v3 = BotVersion(13, "m-1", "m", 3, "x", 11, "Hypothesis: c.")
    verdicts = {
        12: Verdict(False, "won 48 and lost 52 of 100", 48, 52, 0, 0, 0),
        13: Verdict(True, "won 70 and lost 30 of 100", 70, 30, 0, 0, 0),
    }
    content = revision_messages(v3, Study("", ["r"]), [V1, V2, v3], verdicts)[1]["content"]
    assert "Change: b. Result: rejected. It won 48 and lost 52 of 100.\n" in content
    assert "a change to v1: Hypothesis: c. Result: kept. It won 70 and lost 30 of 100." in content


@pytest.fixture
def revise():
    with Store(":memory:") as store:
        v1, v2 = (store.add_version(v.bot, v.code, v.author, notes=v.notes) for v in (V1, V2))

        def run(*texts, reports=("REPORT",)):
            run.client = FakeClient(*texts)
            llm = MeteredLLM(run.client, store, 1.0, sleep=lambda _: None)
            return revise_bot(
                llm, v2, Study("", list(reports)), [v1, v2], {}, test=only_good_passes
            )

        run.store = store
        yield run


def test_a_revision_goes_through_the_same_loop(revise):
    result = revise(text(GOOD), text(BAD, IDEA), text(GOOD, IDEA))
    assert "must start with 'Hypothesis:'" in result.tries[0].problem
    assert [t.problem for t in result.tries[1:]] == ["It played badly.", None]
    assert result.bot.notes == IDEA
    assert [c.task for c in revise.store.calls()][-1] == "revise m-1 v2, try 3"
    assert {c.model for c in revise.store.calls()} == {"m"}  # the bot's own author


@pytest.mark.parametrize("version", [V1, V2])
def test_returning_an_old_version_is_not_a_revision(revise, version):
    result = revise(text(version.code, IDEA), text(GOOD, IDEA))
    assert f"exactly the same as v{version.number}" in result.tries[0].problem
    assert result.bot.code.strip() == GOOD


def test_there_must_be_something_to_learn_from(revise):
    with pytest.raises(ValueError, match="no losses"):
        revise(reports=())


# --- the commands ---------------------------------------------------------------------------


@pytest.fixture
def arena(tmp_path, monkeypatch, capsys):
    """arena(command, ..., replies=[...]) runs a command and returns (exit code, out, err)."""
    monkeypatch.delenv("ARENA_DAILY_LIMIT", raising=False)
    # write_bot's own default test plays real matches; these tests are only about the commands.
    for name in ("write_bot", "revise_bot"):
        real = getattr(writer, name)
        monkeypatch.setattr(writer, name, partial(real, test=only_good_passes))

    def run(*command, replies=()):
        monkeypatch.setattr(llm, "OpenCodeClient", lambda: FakeClient(*replies))
        code = cli.main([*command, "--db", str(tmp_path / "arena.db")])
        return code, *capsys.readouterr()

    run.db = tmp_path / "arena.db"
    return run


def test_write_saves_bots_with_their_author_and_strategy(arena):
    code, out, _ = arena("write", "m", "--count", "2", replies=[text(BAD), text(GOOD), text(GOOD)])
    assert code == 0
    assert "try 1: It played badly." in out and "try 2: passed" in out and "$0.020000" in out
    with Store(arena.db) as store:
        for name in ("m-1", "m-2"):
            (version,) = store.versions(name)
            assert (version.author, version.notes) == ("m", "I paint.")
            assert version.code.strip() == GOOD
        assert store.calls()[-1].task == "write m-2, try 1"

    # A later run carries on counting instead of overwriting.
    assert "m-3" in arena("write", "m", replies=[text(GOOD)])[1]


def test_a_bot_that_never_passes_is_not_saved(arena):
    code, out, _ = arena("write", "m", replies=[text(BAD)] * MAX_TRIES)
    assert code == 1 and "not saved" in out
    with Store(arena.db) as store:
        assert store.versions("m-1") == []


def test_write_keeps_earlier_bots_when_it_has_to_stop(arena):
    replies = [text(GOOD), LLMError("HTTP 402: Insufficient account funds")]
    code, _, err = arena("write", "m", "--count", "3", replies=replies)
    assert code == 2 and "Insufficient" in err
    with Store(arena.db) as store:
        assert len(store.versions("m-1")) == 1


def test_show_prints_a_saved_bot_safely(arena):
    arena("write", "m", replies=[text(GOOD, strategy="Hide\x1b[2J\nthis.")])
    code, out, _ = arena("show", "m-1")
    assert code == 0
    assert "# m-1 v1, by m\n# Hide[2J\n# this." in out and GOOD in out and "\x1b" not in out
    code, _, err = arena("show", "nobody")
    assert code == 2 and "no saved bot called 'nobody'" in err


def test_find_bot_uses_the_newest_version_or_a_file(tmp_path):
    file = tmp_path / "mine.py"
    file.write_text("code")
    with Store(":memory:") as store:
        first = store.add_version("m-1", "old", author="m")
        newest = store.add_version("m-1", "new", author="m")
        assert cli.find_bot(store, "m-1") == newest
        assert cli.find_bot(store, "m-1@1") == first
        for wrong in ("m-1@3", "m-1@", "m-1@x"):
            with pytest.raises(ValueError, match="no version"):
                cli.find_bot(store, wrong)
        assert cli.find_bot(store, str(file)).bot == "mine"


@pytest.fixture
def played(arena):
    """A finished season in which m-1 lost to "rival". Returns m-1's version."""
    with Store(arena.db) as store:
        mine = store.add_version("m-1", BAD, author="m", notes="I paint.")
        rival = store.add_version("rival", "x")
        store.record_match(1, (mine.id, rival.id), run_match((RANDOM, GREEDY), config=SMALL))
        store.save_ratings(1, {v.id: Rating(25, 8, 1) for v in (mine, rival)})
    return mine


def judge_with(monkeypatch, answer):
    def fake(old, new, others, on_step):
        assert (old.number, [o.bot for o in others]) == (1, ["rival"])
        if isinstance(answer, BaseException):
            raise answer
        return Verdict(answer, "won some", 1, 2, 3, 4, 5)

    monkeypatch.setattr(cli, "judge_version", fake)


def test_revise_keeps_a_better_version(arena, played, monkeypatch):
    judge_with(monkeypatch, True)
    code, out, _ = arena("revise", "m-1", replies=[text(GOOD, IDEA)])
    assert code == 0 and "saved as v2" in out and IDEA in out and "v2 KEPT: it won some" in out
    with Store(arena.db) as store:
        new = store.current("m-1")
        assert (new.number, new.parent_id, new.notes) == (2, played.id, IDEA)
    code, _, err = arena("revise", "m-1")
    assert code == 2 and "v2 didn't play in season 1" in err
    assert "# kept: it won some" in arena("show", "m-1")[1]


def test_a_rejected_version_is_saved_but_not_used(arena, played, monkeypatch):
    judge_with(monkeypatch, False)
    code, out, _ = arena("revise", "m-1", replies=[text(GOOD, IDEA)])
    assert code == 0 and "v2 REJECTED: it won some" in out
    with Store(arena.db) as store:
        assert store.current("m-1") == played
        assert len(store.versions("m-1")) == 2
    assert GOOD in arena("show", "m-1@2")[1]
    assert arena("judge", "m-1@2")[0] == 2  # was judged already

    # The next attempt starts from v1 again, and knows what happened to v2.
    code, out, _ = arena("revise", "m-1", replies=[text(GOOD, IDEA), text(GOOD + " + 1", IDEA)])
    assert "exactly the same as v2" in out and "saved as v3" in out


def test_an_interrupted_judgement_can_be_finished_later(arena, played, monkeypatch):
    judge_with(monkeypatch, KeyboardInterrupt())
    code, _, err = arena("revise", "m-1", replies=[text(GOOD, IDEA)])
    assert code == 130 and "arena judge m-1@2" in err
    with Store(arena.db) as store:
        assert store.current("m-1") == played
    judge_with(monkeypatch, True)
    assert "v2 KEPT" in arena("judge", "m-1@2")[1]
    assert arena("judge", "m-1@1")[0] == 2  # has no parent to be compared with


def test_a_failed_revision_is_not_saved(arena, played):
    code, out, _ = arena("revise", "m-1", replies=["no"] * MAX_TRIES)
    assert code == 1 and "not saved" in out
    with Store(arena.db) as store:
        assert len(store.versions("m-1")) == 1
    assert arena("revise", "rival")[0] == 2  # written by a human
