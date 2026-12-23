"""Workers are separate processes, so tests that only concern retrying call _play directly:
a monkeypatch made here would not reach a worker."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from arena.engine.state import GameConfig
from arena.match import run_match
from arena.replay import verify_replay
from arena.runner.errors import SandboxError
from arena.runner.sandbox import LABEL, SandboxedBot
from arena.tournament import pool
from arena.tournament.pool import Job, default_workers, play_all
from arena.tournament.store import BotVersion

BOTS_DIR = Path(__file__).parent.parent / "bots"
TINY = GameConfig(width=10, height=10, max_turns=20)


def version(id, code):
    return BotVersion(id, f"bot{id}", "human", 1, code, None, "")


GREEDY = version(1, (BOTS_DIR / "greedy_bot.py").read_text())
IDLE = version(2, "def act(obs):\n    return {}\n")
BROKEN = version(3, "this is not python")


def containers():
    """Names of the arena containers that exist right now."""
    command = ["docker", "ps", "--all", "--filter", f"label={LABEL}", "--format", "{{.Names}}"]
    return set(subprocess.run(command, capture_output=True, text=True, check=True).stdout.split())


def test_every_job_is_played_once_with_its_own_result():
    jobs = [Job((GREEDY, IDLE), seed) for seed in range(3)]
    jobs += [Job((IDLE, GREEDY), seed) for seed in range(3)]
    results = dict(play_all(jobs, workers=2, config=TINY))
    assert set(results) == set(jobs)
    for job, outcome in results.items():
        assert outcome.replay["seed"] == job.seed
        assert outcome.replay["players"] == [f"{v.bot} v1" for v in job.versions]
        assert outcome.result.winner == job.versions.index(GREEDY)
        assert verify_replay(outcome.replay)


def test_playing_in_parallel_gives_the_same_games_as_one_by_one():
    jobs = [Job((GREEDY, IDLE), seed) for seed in range(4)]
    for job, outcome in play_all(jobs, workers=2, config=TINY):
        bots = (SandboxedBot(GREEDY.code), SandboxedBot(IDLE.code))
        alone = run_match(bots, seed=job.seed, config=TINY)
        assert outcome.replay["turns"] == alone.replay["turns"]


def test_a_broken_bot_forfeits_without_hurting_other_matches():
    jobs = [Job((BROKEN, IDLE), 0), Job((GREEDY, IDLE), 0)]
    results = dict(play_all(jobs, workers=2, config=TINY))
    assert results[jobs[0]].result.forfeits == (0,)
    assert results[jobs[1]].result.forfeits == ()


def test_stopping_early_cleans_up():
    before = containers()
    results = play_all([Job((GREEDY, IDLE), s) for s in range(50)], workers=2, config=TINY)
    next(results)
    started = time.monotonic()
    results.close()
    assert time.monotonic() - started < 20  # it didn't play the other 49 first
    assert containers() <= before


def test_docker_trouble_is_retried(monkeypatch):
    calls = []

    def flaky(*args, **kwargs):
        calls.append(kwargs["seed"])
        if len(calls) < pool.ATTEMPTS:
            raise SandboxError("hiccup")
        return "the outcome"

    monkeypatch.setattr(pool, "run_match", flaky)
    monkeypatch.setattr(pool, "RETRY_SECONDS", 0)
    assert pool._play(Job((GREEDY, IDLE), 7), TINY) == "the outcome"
    assert calls == [7] * pool.ATTEMPTS


def test_docker_trouble_that_lasts_is_an_error_not_a_loss(monkeypatch):
    def broken(*args, **kwargs):
        raise SandboxError("Docker is down")

    monkeypatch.setattr(pool, "run_match", broken)
    monkeypatch.setattr(pool, "RETRY_SECONDS", 0)
    with pytest.raises(SandboxError, match="Docker is down"):
        pool._play(Job((GREEDY, IDLE), 0), TINY)


def test_a_failure_in_a_worker_reaches_the_caller(monkeypatch):
    # Workers inherit environment variables, so they really can't reach Docker.
    monkeypatch.setattr(pool, "ensure_image", lambda: None)
    monkeypatch.setenv("DOCKER_HOST", "tcp://127.0.0.1:1")
    with pytest.raises(SandboxError):
        list(play_all([Job((GREEDY, IDLE), 0)], workers=1, config=TINY))


def test_ctrl_c_stops_quickly_and_leaves_no_containers(tmp_path):
    before = containers()
    script = tmp_path / "season.py"
    script.write_text(
        "import signal\n"
        "from arena.tournament.pool import Job, play_all\n"
        "from arena.tournament.store import BotVersion\n"
        "if __name__ == '__main__':\n"
        # Ctrl+C is ignored in background jobs, and that is inherited, so switch it back on.
        "    signal.signal(signal.SIGINT, signal.default_int_handler)\n"
        "    v = [BotVersion(i, 'b', 'human', i, 'def act(obs): return {}', None, '')"
        " for i in (1, 2)]\n"
        "    for _ in play_all([Job((v[0], v[1]), s) for s in range(200)], workers=2):\n"
        "        print('finished one', flush=True)\n"
    )
    # A new session makes this a process group of its own, like a command in a terminal.
    process = subprocess.Popen(
        [sys.executable, str(script)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        assert b"finished one" in process.stdout.readline()
        os.killpg(process.pid, signal.SIGINT)  # what Ctrl+C does: signals the whole group
        process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
    assert process.returncode != 0
    assert containers() <= before


@pytest.mark.parametrize(
    ("cpus", "memory_gb", "expected"),
    [
        (1, 1, 1),  # never zero
        (4, 16, 1),
        (16, 11, 6),
        (64, 128, 24),  # no fixed maximum
        (64, 4, 5),  # plenty of CPU, but memory runs out first
    ],
)
def test_default_workers_depend_on_the_machine(monkeypatch, cpus, memory_gb, expected):
    monkeypatch.delenv("ARENA_WORKERS", raising=False)
    monkeypatch.setattr(pool, "_cpu_threads", lambda: cpus)
    monkeypatch.setattr(pool, "_memory_mb", lambda: memory_gb * 1024)
    assert default_workers() == expected


def test_workers_can_be_chosen_by_hand(monkeypatch):
    monkeypatch.setenv("ARENA_WORKERS", "40")
    assert default_workers() == 40


@pytest.mark.parametrize("value", ["0", "-2", "many", "1.5"])
def test_a_bad_worker_setting_is_refused(monkeypatch, value):
    monkeypatch.setenv("ARENA_WORKERS", value)
    with pytest.raises(ValueError, match="ARENA_WORKERS"):
        default_workers()
