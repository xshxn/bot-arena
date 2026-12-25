import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from arena import browser
from arena.agents.study import report
from arena.match import load_bot, run_match

ROOT = Path(__file__).parents[1]
RANDOM = (ROOT / "bots" / "random_bot.py").read_text()
GREEDY = (ROOT / "bots" / "greedy_bot.py").read_text()
LAZY = "def act(obs):\n    return {}\n"


def quiet(player, turn):
    pass


@pytest.fixture(scope="module")
def bundle():
    spec = importlib.util.spec_from_file_location("bundle", ROOT / "scripts" / "bundle.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_bundled_files_are_up_to_date(bundle):
    for path, text in bundle.bundle().items():
        assert path.read_text(encoding="utf-8") == text, "run: uv run python scripts/bundle.py"


def test_a_match_ends_the_same_as_in_the_arena():
    beats = []
    played = json.loads(browser.play(GREEDY, RANDOM, 7, lambda *beat: beats.append(beat)))
    bots = [load_bot(ROOT / "bots" / f"{name}_bot.py") for name in ("greedy", "random")]
    expected = run_match(tuple(bots), seed=7)
    assert played["winner"] == expected.result.winner
    assert played["scores"] == list(expected.result.scores)
    assert played["errors"] == [0, 0]
    assert len(played["replay"]["frames"]) == 301
    assert beats[:3] == [(0, 0), (1, 0), (0, 1)] and len(beats) == 600


def test_a_working_bot_passes_the_trial():
    beats = []
    result = json.loads(browser.trial(GREEDY, RANDOM, lambda *beat: beats.append(beat)))
    assert result == {"problem": None, "wins": 4}
    assert beats[-1][1] == 1199  # four matches, counted on


def test_a_bot_that_does_nothing_fails_the_trial():
    result = json.loads(browser.trial(LAZY, RANDOM, quiet))
    assert "won only 0 of 4" in result["problem"]


@pytest.mark.parametrize(
    ("code", "problem"),
    [
        (
            "def act(obs):\n    return 1 / 0\n",
            "ZeroDivisionError: division by zero (bot.py line 2)",
        ),
        ("def act(obs):\n    raise SystemExit\n", "SystemExit"),
        ("def act(obs):\n    return {1, 2}\n", "not JSON serializable"),
        ("def act(obs):\n    return 'x' * 99999\n", "far too long"),
        ("import nothing_like_this\n", "couldn't be started"),
        ("exit()\n", "couldn't be started"),
    ],
)
def test_the_model_is_told_what_broke(code, problem):
    assert problem in json.loads(browser.trial(code, RANDOM, quiet))["problem"]


def test_a_slow_bot_fails_its_turns(monkeypatch):
    monkeypatch.setattr(browser, "TURN_SECONDS", -1)
    played = json.loads(browser.play(LAZY, LAZY, 1, quiet))
    assert played["errors"] == [10, 10]
    assert played["forfeits"] == [0, 1]


def test_a_bot_cannot_change_what_its_opponent_sees():
    vandal = "def act(obs):\n    obs.clear()\n    return {}\n"
    played = json.loads(browser.play(vandal, GREEDY, 3, quiet))
    assert played["errors"] == [0, 0] and played["winner"] == 1


def test_a_reply_is_split_into_strategy_and_code():
    good = json.loads(browser.read_reply(f"I wait.\n\n```python\n{LAZY}```", False))
    assert good == {"strategy": "I wait.", "code": LAZY, "hypothesis": "", "change": ""}
    assert "no complete" in json.loads(browser.read_reply("Sorry, no.", False))["problem"]
    assert "cut off" in json.loads(browser.read_reply("```python\n", True))["problem"]
    broken = json.loads(browser.read_reply("```python\ndef act(obs) return\n```", False))
    assert "syntax error on line 1" in broken["problem"]


def test_a_new_version_comes_with_its_idea():
    reply = f"**Hypothesis:** Too slow.\n\nChange: Run.\n\n```python\n{LAZY}```"
    read = json.loads(browser.read_reply(reply, False))
    assert (read["hypothesis"], read["change"], read["code"]) == ("Too slow.", "Run.", LAZY)


def test_the_loser_gets_the_same_report_as_in_the_arena():
    played = json.loads(browser.play(GREEDY, RANDOM, 7, quiet, True))
    bots = [load_bot(ROOT / "bots" / f"{name}_bot.py") for name in ("greedy", "random")]
    assert played["winner"] == 0
    assert played["report"] == report(run_match(tuple(bots), seed=7).replay, 1)
    assert json.loads(browser.play(GREEDY, RANDOM, 7, quiet))["report"] is None


def test_a_bot_that_crashes_gets_a_report_with_its_error():
    broken = "def act(obs):\n    return 1 / 0\n"
    played = json.loads(browser.play(LAZY, broken, 1, quiet, True))
    assert played["winner"] == 0
    assert "so you forfeited" in played["report"]
    assert "ZeroDivisionError" in played["report"]


def test_the_browser_needs_no_database(bundle):
    """Python in the browser comes without sqlite3, so nothing we send may import it."""
    code = "import sys; import arena.browser; print('sqlite3' in sys.modules)"
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert run.stdout.strip() == "False"


def test_the_visitor_prompt_is_the_same_as_in_the_arena(bundle):
    from arena.agents.prompt import first_messages, visitor_prompt

    prompt = visitor_prompt()
    system, user = first_messages()
    assert prompt["system"] == system["content"]
    assert prompt["start"] == user["content"]
    assert prompt["wish"].count("{idea}") == 1
    assert prompt["hint"].count("{hint}") == 1
    assert prompt["start"].startswith(prompt["rules"])


def test_visitors_get_every_bot_as_an_opponent(bundle):
    bots = bundle.opponents()
    assert [bot["author"] == "human" for bot in bots] == [True] * 10 + [False] * 4
    assert all(browser.check_code(bot["code"]) for bot in bots)
