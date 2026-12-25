"""The numbers and charts from the experiments, on a small made-up run."""

import importlib.util
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from arena.tournament.exam import ExamResult
from arena.tournament.store import Rating, Step, Store, Verdict

SCRIPT = Path(__file__).parent.parent / "scripts" / "plot_experiments.py"
BOTS = ["claude-haiku-5-5-1", "gpt-6-luna-1"]


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("plot_experiments", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fill(store, improves):
    """Two generations. The bots in `improves` get a better version, then a rejected one; the
    others get a rejected one, then lose no matches."""
    starts = [store.add_version(bot, bot, author=bot[:-2]) for bot in BOTS]
    rivals = [store.add_version(name, name) for name in ("greedy_bot", "collector_bot")]
    store.save_ratings(1, {v.id: Rating(25, 8, 1) for v in starts + rivals})
    run = store.start_evolution(starts, field=rivals[:1], generations=2, held_out=rivals[1:])
    for start in starts:
        good = start.bot in improves
        for generation in (1, 2):
            if generation == 2 and not good:
                step = Step(None, "it lost no matches")
                store.save_step(run.id, generation, start.bot, step)
                continue
            trace = store.start_trace(start.bot, start.id)
            attempt = store.start_try(trace, 1)
            call = store.start_call("model", "revise", try_id=attempt)
            store.finish_call(call, input_tokens=1, output_tokens=1, cost=0.002, seconds=1)
            store.finish_try(attempt, None if good else "a syntax error")
            code = f"{start.bot} {generation}"
            new = store.add_version(start.bot, code, author=start.author, parent_id=start.id)
            store.finish_trace(trace, new.id)
            accepted = good and generation == 1
            store.save_verdict(new.id, Verdict(accepted, "", 60, 40, 0, 1, 0))
            store.save_step(run.id, generation, start.bot, Step(new.id, None))
            if accepted:
                store.save_exam(start.id, new.id, {rivals[1].id: ExamResult(40, 10, 30, 21, 1)})


@pytest.fixture
def runs(script):
    result = {}
    for name in script.RUNS:
        with Store(":memory:") as store:
            fill(store, BOTS if name == "control" else BOTS[:1])
            result[name] = script.read_run(store)
    return script.fill_unchanged(result)


def test_a_run_is_summed_up_per_bot(runs):
    haiku, luna = runs["control"]
    assert (haiku.before, haiku.after, haiku.games, haiku.gain) == (10, 30, 40, 20)
    assert haiku.generations == ["kept", "rejected"]
    assert haiku.cents == pytest.approx(0.4)
    assert haiku.chance < 0.001
    assert (luna.replies, luna.problems) == (2, [])


def test_a_bot_that_never_changed_keeps_its_score_from_the_other_runs(runs):
    luna = runs["strict"][1]
    assert luna.generations == ["rejected", "no losses"]
    assert (luna.before, luna.after, luna.games, luna.chance) == (10, 10, 40, 1.0)
    assert luna.problems == ["a syntax error"]


def test_rewrites_that_were_never_judged_do_not_count(script, runs):
    assert script.kept_of(runs["control"]) == (2, 4)
    assert script.kept_of(runs["strict"]) == (1, 3)


def test_luck_treats_each_bot_as_one_observation(script):
    assert script.luck([5, 5, 5, 5, 5, 5]) == 2 / 64  # only all plus or all minus gets this far
    assert script.luck([10, -10]) == 1.0
    assert script.luck([1000]) == 1.0  # one bot can't show anything, however big the difference
    assert script.luck([0, 0]) == 1.0


def test_runs_are_compared_bot_by_bot(script, runs):
    result = script.compare(runs["control"], runs["strict"])
    assert (result["differences"], result["total"]) == ([0, -20], -20)


def test_the_charts_are_valid_and_show_the_numbers(script, runs):
    for draw in (script.draw_exam, script.draw_rewrites, script.draw_cost):
        words = " ".join(ET.fromstring(draw(runs)).itertext())
        assert "nan" not in words
    assert "2 of 4 kept" in script.draw_rewrites(runs)


def test_a_missing_exam_is_reported(script):
    with Store(":memory:") as store:
        fill(store, BOTS)
        store._db.execute("DELETE FROM exams")
        with pytest.raises(SystemExit, match="hasn't taken its exam"):
            script.read_run(store)
