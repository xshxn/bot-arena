"""Run the experiments: the same bots improve three times, and only one thing changes each time.

    control     the normal way
    strict      a new version must also be clearly better against bots that never change
    no-reports  the models see only their results, not why they lost

Every run starts from its own copy of the same database, with the same bots, and ends with an exam
against bots that were held out. It takes hours, so it does what is missing and skips the rest:
stop it whenever you like and start it again with the same command.

    uv run --env-file .env python scripts/experiments.py START.db data/experiments
"""

from __future__ import annotations

import argparse
import sqlite3
import time
from pathlib import Path

from arena import cli
from arena.agents.evolve import evolve, is_finished, start, summary
from arena.agents.llm import BudgetError, LLMError, MeteredLLM, OpenCodeClient
from arena.runner.errors import SandboxError
from arena.tournament.store import Evolution, Store

RUNS = {"control": {}, "strict": {"strict": True}, "no-reports": {"reports": False}}
BOTS = [f"{model}-{n}" for n in (1, 2, 3) for model in ("gpt-6-luna", "claude-haiku-5-5")]
HELD_OUT = ["collector_bot", "blocker_bot", "spreader_bot"]
GENERATIONS = 5
FAILURES = 10  # give up after this many in a row
WAIT_SECONDS = 60.0


def say(text: str) -> None:
    print(f"[{time.strftime('%H:%M')}] {text}", flush=True)


def copy_database(source: Path, target: Path) -> None:
    """A consistent copy, even if something is using the original."""
    target.parent.mkdir(parents=True, exist_ok=True)
    old, new = sqlite3.connect(f"file:{source}?mode=ro", uri=True), sqlite3.connect(target)
    old.backup(new)
    old.close()
    new.close()


def improve(store: Store, llm: MeteredLLM, run: Evolution) -> None:
    """Finish the run, also if a model or Docker is out of order for a few minutes."""
    failures = 0
    while not is_finished(store, run):
        done = len(store.steps(run.id))
        try:
            evolve(store, llm, run, say)
        except BudgetError:
            raise  # waiting a minute won't help
        except (LLMError, SandboxError) as error:
            failures = 1 if len(store.steps(run.id)) > done else failures + 1
            say(f"trouble ({failures} in a row): {error}")
            if failures == FAILURES:
                raise
            time.sleep(WAIT_SECONDS)


def examine(store: Store, run: Evolution, database: Path) -> None:
    for bot, start_id in zip(run.bots, run.starts, strict=True):
        current = store.current(bot)
        assert current is not None  # it had a version when the run started
        if not store.has_exam(start_id, current.id):
            say(f"exam for {bot}")
            if code := cli.main(["exam", bot, "--db", str(database)]):
                raise SystemExit(code)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("start", type=Path, help="database with a season these bots played in")
    parser.add_argument("folder", type=Path, help="where each run gets its own database")
    args = parser.parse_args()
    client = OpenCodeClient()
    for name, settings in RUNS.items():
        database = args.folder / f"{name}.db"
        say(f"=== {name} ===")
        if not database.exists():
            copy_database(args.start, database)
        with Store(database) as store:
            run = store.last_evolution()
            if run is None:
                bots = [cli.find_bot(store, bot) for bot in BOTS]
                held_out = [cli.find_bot(store, bot) for bot in HELD_OUT]
                run = start(store, bots, GENERATIONS, held_out, **settings)
            improve(store, MeteredLLM(client, store), run)
            for line in summary(store, run):
                say(line)
            examine(store, run, database)
    say("all done")


if __name__ == "__main__":
    main()
