"""The script that runs the experiments. Models, matches and exams are all fake here."""

import importlib.util
import sys
from pathlib import Path

import pytest

from arena.agents.llm import BudgetError, LLMError
from arena.tournament.exam import ExamResult
from arena.tournament.store import Rating, Step, Store

SCRIPT = Path(__file__).parent.parent / "scripts" / "experiments.py"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("experiments", SCRIPT)
    lab = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lab)

    source = tmp_path / "start.db"
    with Store(source) as store:
        bots = [store.add_version(name, name, author=name[:-2]) for name in lab.BOTS]
        others = [store.add_version(name, name) for name in [*lab.HELD_OUT, "greedy_bot"]]
        store.save_ratings(1, {v.id: Rating(25, 8, 1) for v in bots + others})

    lab.trouble = []  # what the next calls of evolve() raise
    lab.exams = []

    def fake_evolve(store, llm, run, say):
        """One bot per call, then trouble if there is any left. New versions stay parentless, so
        they count straight away."""
        for generation in range(1, run.generations + 1):
            for bot in run.bots:
                if (generation, bot) not in store.steps(run.id):
                    if lab.trouble:
                        raise lab.trouble.pop(0)
                    if generation == 1:
                        store.add_version(bot, bot + " improved", author=bot[:-2])
                    store.save_step(run.id, generation, bot, Step(None, "fake"))

    def fake_command(command):
        _, bot, _, database = command
        lab.exams.append((Path(database).stem, bot))
        with Store(database) as store:
            old, new = store.versions(bot)
            opponents = store.last_evolution().held_out
            store.save_exam(old.id, new.id, {i: ExamResult(1, 0, 1, 1, 0) for i in opponents})
        return 0

    monkeypatch.setattr(lab, "evolve", fake_evolve)
    monkeypatch.setattr(lab.cli, "main", fake_command)
    monkeypatch.setattr(lab, "OpenCodeClient", lambda: None)
    monkeypatch.setattr(lab, "WAIT_SECONDS", 0)
    monkeypatch.setattr(sys, "argv", ["experiments", str(source), str(tmp_path / "runs")])
    lab.folder, lab.source = tmp_path / "runs", source
    return lab


def test_the_runs_differ_in_one_setting_only(lab):
    lab.main()
    runs = {}
    for name in lab.RUNS:
        with Store(lab.folder / f"{name}.db") as store:
            runs[name] = store.last_evolution()
    assert {name: (run.strict, run.reports) for name, run in runs.items()} == {
        "control": (False, True),
        "strict": (True, True),
        "no-reports": (False, False),
    }
    same = {(r.generations, r.bots, r.starts, r.field, r.held_out) for r in runs.values()}
    assert len(same) == 1
    assert sorted(runs["control"].bots) == sorted(lab.BOTS)
    assert len(runs["control"].held_out) == 3 and len(runs["control"].field) == 1
    with Store(lab.source) as store:
        assert store.last_evolution() is None  # the starting point stays as it was


def test_starting_again_does_only_what_is_missing(lab, monkeypatch):
    monkeypatch.setattr(lab, "FAILURES", 1)
    lab.trouble = [LLMError("down")]
    with pytest.raises(LLMError):
        lab.main()
    assert lab.exams == []
    lab.main()
    assert len(lab.exams) == 3 * len(lab.BOTS)
    lab.main()
    assert len(lab.exams) == 3 * len(lab.BOTS)


def test_short_trouble_is_waited_out(lab):
    lab.trouble = [LLMError("silent for 90s")] * (lab.FAILURES - 1)
    lab.main()
    assert len(lab.exams) == 3 * len(lab.BOTS)


@pytest.mark.parametrize("trouble", [[LLMError("down")] * 10, [BudgetError("limit")]])
def test_lasting_trouble_stops_everything(lab, trouble):
    lab.trouble = list(trouble)
    with pytest.raises(LLMError):
        lab.main()
    assert lab.trouble == [] and lab.exams == []


def test_a_failed_exam_is_not_ignored(lab, monkeypatch):
    monkeypatch.setattr(lab.cli, "main", lambda command: 2)
    with pytest.raises(SystemExit):
        lab.main()
