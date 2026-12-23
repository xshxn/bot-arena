"""Play many matches at the same time.

Each match runs in its own worker process, not a thread. Python runs one thread at a time, so
with threads one match's engine work would eat into another bot's 0.2 seconds.

More matches at once is faster overall, but every bot answers more slowly, and past some point
good bots miss the time limit through no fault of their own. Measured on a 16-thread laptop,
using a bot that needs about 70 ms per move when it has the machine to itself:

    at once    slowest answer    unfair timeouts
       1           164 ms               0
       6           147 ms               0
       8           194 ms               0        (the limit is 200 ms)
      12           208 ms              51

So the default is 3 matches per 8 CPU threads (6 on that laptop), or fewer if memory is short.
It's a starting point, not a guarantee: another machine's CPU may be faster or slower. Set
ARENA_WORKERS to choose the number yourself.
"""

from __future__ import annotations

import multiprocessing
import os
import signal
import time
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass

from arena.engine.state import GameConfig
from arena.match import MatchOutcome, run_match
from arena.runner.errors import SandboxError
from arena.runner.sandbox import SandboxedBot, ensure_image
from arena.tournament.store import BotVersion

MATCH_MB = 400  # two bots at their 128 MB limit, plus the worker and Docker's own processes
ATTEMPTS = 3
RETRY_SECONDS = 1.0  # doubles after each failure


def default_workers() -> int:
    """How many matches this machine should play at once: ARENA_WORKERS if it's set, or else
    a number worked out from the CPU threads and memory."""
    chosen = os.environ.get("ARENA_WORKERS")
    if chosen:
        if not chosen.isdecimal() or int(chosen) < 1:
            raise ValueError(f"ARENA_WORKERS must be a whole number above 0, not {chosen!r}")
        return int(chosen)
    by_cpu = _cpu_threads() * 3 // 8
    by_memory = _memory_mb() // 2 // MATCH_MB  # leave half for everything else
    return max(1, min(by_cpu, by_memory))


def _cpu_threads() -> int:
    return len(os.sched_getaffinity(0))  # only the ones this process may use


def _memory_mb() -> int:
    return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 2**20


@dataclass(frozen=True)
class Job:
    """A match that should be played. versions[0] plays as player 0."""

    versions: tuple[BotVersion, BotVersion]
    seed: int


def play_all(
    jobs: Iterable[Job],
    workers: int | None = None,
    config: GameConfig | None = None,
) -> Iterator[tuple[Job, MatchOutcome]]:
    """Play every job in sandboxes, yielding each one as soon as it finishes, in any order.

    Raises SandboxError if a match can't be played even after retrying. Results already
    yielded are fine; matches that hadn't finished are dropped, never scored.
    """
    ensure_image()  # download it once here, rather than in every worker at the same time
    # "spawn" starts workers fresh, instead of copying this process with its open database.
    pool = ProcessPoolExecutor(
        workers or default_workers(),
        mp_context=multiprocessing.get_context("spawn"),
        initializer=_ignore_ctrl_c,
    )
    try:
        futures = {pool.submit(_play, job, config): job for job in jobs}
        for future in as_completed(futures):
            yield futures.pop(future), future.result()
    finally:
        # Also runs on an error, on Ctrl+C, or if the caller stops early: skip what hasn't
        # started, and wait for running matches so that they remove their containers.
        pool.shutdown(cancel_futures=True)


def _play(job: Job, config: GameConfig | None) -> MatchOutcome:
    """Runs in a worker. Docker trouble is retried from the start; a bot's failure is not."""
    names = tuple(f"{v.bot} v{v.number}" for v in job.versions)
    for attempt in range(ATTEMPTS):
        try:
            bots = (SandboxedBot(job.versions[0].code), SandboxedBot(job.versions[1].code))
            return run_match(bots, names=names, seed=job.seed, config=config)
        except SandboxError:
            if attempt == ATTEMPTS - 1:
                raise
            time.sleep(RETRY_SECONDS * 2**attempt)
    raise AssertionError("unreachable")


def _ignore_ctrl_c() -> None:
    """Ctrl+C reaches every process. Only the main one should react; it then stops the rest."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
