"""The sandbox, attacked by the bots in bots/evil/. These tests need Docker."""

import os
import subprocess
import time
from pathlib import Path

import pytest

from arena.engine.state import GameConfig
from arena.match import MAX_FAILED_TURNS, run_match
from arena.runner import sandbox
from arena.runner.errors import BotDisqualifiedError, BotError, SandboxError
from arena.runner.sandbox import Limits, SandboxedBot

BOTS_DIR = Path(__file__).parent.parent / "bots"
SMALL = GameConfig(width=10, height=10, max_turns=20)
PATIENT = Limits(turn_seconds=5)  # for tests that aren't about time: CI machines can be slow


def docker_works() -> bool:
    try:
        return subprocess.run(["docker", "info"], capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


# On CI these must never be skipped silently, so there a missing Docker is a failure.
pytestmark = pytest.mark.skipif(
    not os.environ.get("CI") and not docker_works(), reason="Docker isn't running"
)


def do_nothing(obs):
    return {}


def fight(path: str, limits: Limits | None = None):
    """Sandboxed bot (player 0) against a bot that never moves."""
    return run_match((SandboxedBot.from_file(BOTS_DIR / path, limits), do_nothing), config=SMALL)


# --- normal bots ------------------------------------------------------------------------


def test_sandbox_plays_exactly_like_an_in_process_bot():
    from arena.match import load_bot

    def bots(load):
        return load(BOTS_DIR / "greedy_bot.py"), load(BOTS_DIR / "random_bot.py")

    sandboxed = run_match(
        bots(lambda path: SandboxedBot.from_file(path, PATIENT)), seed=4, config=SMALL
    )
    assert sandboxed.errors == (0, 0)
    assert sandboxed.replay == run_match(bots(load_bot), seed=4, config=SMALL).replay


def test_each_match_gets_a_fresh_container():
    bot = SandboxedBot("n = 0\ndef act(obs):\n global n\n n += 1\n return n", PATIENT)
    for _ in range(2):
        with bot:
            assert [bot({}), bot({})] == [1, 2]


def test_crash_is_reported_with_its_line_number():
    with SandboxedBot("def act(obs):\n    return 1 / obs['x']", PATIENT) as bot:
        with pytest.raises(BotError, match=r"ZeroDivisionError: .* \(bot.py line 2\)"):
            bot({"x": 0})
        assert bot({"x": 1}) == 1  # one crash doesn't end the bot


@pytest.mark.parametrize("source", ["def act(obs) return", "x = 1", "raise SystemExit"])
def test_bot_that_does_not_load_is_disqualified(source):
    with SandboxedBot(source) as bot, pytest.raises(BotDisqualifiedError, match="failed to load"):
        bot({})


# --- time limits ------------------------------------------------------------------------


def test_late_answer_is_not_used_for_the_next_turn():
    source = "import time\ndef act(obs):\n time.sleep(obs['sleep'])\n return obs['id']"
    with SandboxedBot(source, Limits(turn_seconds=0.5)) as bot:
        assert bot({"id": "a", "sleep": 0}) == "a"
        with pytest.raises(BotError, match="no move within"):
            bot({"id": "b", "sleep": 0.7})
        assert bot({"id": "c", "sleep": 0}) == "c"  # not "b", which arrives first


def test_thinking_time_for_the_whole_match_is_limited():
    source = "import time\ndef act(obs):\n time.sleep(0.2)"
    with SandboxedBot(source, Limits(turn_seconds=2, match_seconds=0.5)) as bot:
        for _ in range(3):
            bot({})
        with pytest.raises(BotDisqualifiedError, match="thinking time"):
            bot({})


def test_bot_that_never_reads_cannot_block_the_arena():
    """Send far more than a pipe holds to a bot that isn't reading."""
    limits = Limits(turn_seconds=0.2)
    with SandboxedBot("def act(obs):\n while True: pass", limits) as bot:
        with pytest.raises(BotError):
            bot({})  # also waits for the container to start
        started = time.monotonic()
        for _ in range(3):
            with pytest.raises(BotError):
                bot({"padding": "x" * 5_000_000})
        assert time.monotonic() - started < 5


# --- evil bots --------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["fork_bomb", "disk_writer", "network", "snooper", "syscalls"])
def test_escape_attempt_fails_and_bot_plays_on(name, monkeypatch):
    monkeypatch.setenv("OPENCODE_API_KEY", "fake")  # something for snooper to look for
    out = fight(f"evil/{name}.py", Limits(turn_seconds=5, load_seconds=10))
    assert out.last_error[0] is None  # it would say "ESCAPED: ..."
    assert out.result.winner == 0  # it really did play, rather than failing for another reason


def test_garbage_output_is_skipped():
    out = fight("evil/garbage_output.py", PATIENT)
    assert out.last_error[0] is None
    assert out.result.winner == 0


def test_infinite_loop_forfeits_after_too_many_timeouts():
    out = fight("evil/infinite_loop.py")
    assert out.result.forfeits == (0,)
    assert out.errors[0] == MAX_FAILED_TURNS


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("load_loop", "didn't finish loading"),
        ("quitter", "process died"),
        ("memory_hog", "process died"),
        ("output_flood", "sent more than"),
    ],
)
def test_bot_that_cannot_continue_forfeits_at_once(name, reason):
    out = fight(f"evil/{name}.py", PATIENT)
    assert out.result.forfeits == (0,)
    assert out.errors[0] == 1
    assert reason in out.last_error[0]


# --- the arena's own failures -----------------------------------------------------------


def test_no_containers_left_behind():
    bot = SandboxedBot.from_file(BOTS_DIR / "evil/infinite_loop.py")
    with bot:
        bot.launch()
        name = bot._name
        with pytest.raises(BotError):
            bot({})
    listed = subprocess.run(
        ["docker", "ps", "--all", "--quiet", "--filter", f"name={name}"], capture_output=True
    )
    assert listed.stdout == b""


def test_broken_docker_stops_the_match_instead_of_blaming_the_bot(monkeypatch):
    monkeypatch.setattr(
        sandbox, "docker_command", lambda name, limits: ["sh", "-c", "echo oops >&2"]
    )
    with pytest.raises(SandboxError, match="oops"):
        fight("greedy_bot.py")


def test_docker_stopping_mid_match_is_not_blamed_on_the_bot(monkeypatch):
    dies_on_second_turn = """
import os
def act(obs):
    if obs["turn"] == 1:
        os._exit(0)
    return {}
"""
    with SandboxedBot(dies_on_second_turn, PATIENT) as bot:
        bot({"turn": 0})
        with monkeypatch.context() as patch:
            patch.setenv("DOCKER_HOST", "tcp://127.0.0.1:1")  # as if Docker had just stopped
            with pytest.raises(SandboxError, match="Docker stopped"):
                bot({"turn": 1})


def test_terminal_escape_codes_are_removed_from_errors():
    source = "def act(obs): raise ValueError('\\x1b[2Jhi')"
    with SandboxedBot(source, PATIENT) as bot, pytest.raises(BotError) as caught:
        bot({})
    assert "\x1b" not in str(caught.value) and "hi" in str(caught.value)
