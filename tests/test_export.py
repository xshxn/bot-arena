"""The website's data. Matches are played without the sandbox, by our own bots."""

import importlib.util
import json
from pathlib import Path

import pytest

from arena.engine.state import GameConfig
from arena.match import load_bot, run_match
from arena.tournament.store import Rating, Store, Verdict

ROOT = Path(__file__).parent.parent
SMALL = GameConfig(width=12, height=12, max_turns=80)


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("export", ROOT / "scripts" / "export.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def match():
    bots = tuple(load_bot(ROOT / "bots" / f"{name}_bot.py") for name in ("greedy", "random"))
    return run_match(bots, seed=3, config=SMALL)


def test_a_compact_replay_still_holds_the_whole_match(script, match):
    small = script.compact_replay(match.replay)
    assert len(small["frames"]) == 81
    board = {}
    for frame in small["frames"]:
        for value in frame["p"]:
            board[value // 2] = value % 2
    painted = list(board.values())
    assert [painted.count(0), painted.count(1)] == list(match.result.scores)
    last = match.replay["turns"][-1]
    units = small["frames"][-1]["u"]
    assert [units[i : i + 4] for i in range(0, len(units), 4)] == last["units"]
    assert small["frames"][-1]["e"] == [x + y * 12 for x, y in last["energy_cells"]]
    assert len(json.dumps(small)) < len(json.dumps(match.replay)) / 2


def test_leads(script, match):
    lead = script.leads(match.replay)
    assert lead[0] == 0  # both start with the same number of cells
    assert lead[-1] == match.result.scores[0] - match.result.scores[1]


@pytest.mark.parametrize(
    ("notes", "expected"),
    [
        ("I paint\na lot.", {"strategy": "I paint a lot."}),
        ("Hypothesis: a.\n\nChange: b.", {"hypothesis": "a.", "change": "b."}),
        ("Hypothesis: only this.", {"hypothesis": "only this.", "change": ""}),
        ("", {"strategy": ""}),
    ],
)
def test_split_notes(script, notes, expected):
    assert script.split_notes(notes) == expected


def test_everything_the_website_needs(script, match, tmp_path):
    with Store(tmp_path / "arena.db") as store:
        with pytest.raises(ValueError, match="no finished season"):
            script.export(store, tmp_path)
        v1 = store.add_version("m-1", "old code", author="m", notes="I paint.")
        v2 = store.add_version("m-1", "new code", "m", v1.id, "Hypothesis: a. Change: b.")
        store.save_verdict(v2.id, Verdict(True, "won 60", 60, 40, 0, 5, 1))
        human = store.add_version("greedy_bot", '"""Takes the best cell. Simple."""')
        store.record_match(1, (v2.id, v1.id), match)
        store.record_match(1, (v2.id, human.id), match)
        store.save_ratings(
            1, {v2.id: Rating(30, 1, 2), human.id: Rating(25, 1, 1), v1.id: Rating(20, 1, 1)}
        )
        store.finish_call(store.start_call("m", "write"), 1.0, cost=0.25)
        script.export(store, tmp_path / "out")

    def read(name):
        return json.loads((tmp_path / "out" / name).read_text())

    assert [row["score"] for row in read("leaderboard.json")] == [27.0, 22.0, 17.0]
    top, middle, last = read("leaderboard.json")
    assert (top["about"], middle["about"]) == ("", "Takes the best cell.")
    # Player 0 won both matches; the other two never met.
    assert top["against"] == [None, [1, 0, 0], [1, 0, 0]]
    assert middle["against"] == [[0, 0, 1], None, None]
    assert last["against"] == [[0, 0, 1], None, None]
    (bot,) = read("bots.json")  # humans have no family tree
    assert (bot["bot"], bot["current"]) == ("m-1", 2)
    assert [(v["version"], v["parent"]) for v in bot["versions"]] == [(1, None), (2, 1)]
    assert bot["versions"][1]["verdict"]["accepted"] is True
    assert bot["versions"][1]["verdict"]["needed"] == 59
    assert read("code/m-1.json") == {"1": "old code", "2": "new code"}
    replays = read("replays.json")
    assert "evolution" in {r["kind"] for r in replays}
    for about in replays:
        assert read(f"replays/{about['id']}.json")["scores"] == about["scores"]
    assert read("site.json") == {
        "matches": 2,
        "versions": 2,
        "rewrites": 1,
        "kept": 1,
        "requests": 1,
        "cost": 0.25,
    }


def test_experiments_keep_the_results_but_not_the_messages(script):
    results = json.loads((ROOT / "docs" / "experiments" / "results.json").read_text())
    runs = script.experiments(results)
    assert list(runs) == ["control", "strict", "no-reports"]
    assert sum(bot["after"] for bot in runs["control"]) == results["runs"]["control"]["after"]
    assert all("problems" not in bot for bots in runs.values() for bot in bots)
