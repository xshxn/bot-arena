"""The arena's database: bots, every version of their code, matches, ratings and AI requests.

It's one SQLite file, so there is no server to run. The main tables:

    bots 1──* bot_versions 1──* matches   (each match has two versions)
                   │       1──* ratings   (one per season)
                   └─ parent_id: the version this one was improved from

A fifth table, llm_calls, logs every request to a language model and what it cost.

Matches point at a version, not a bot: a bot's code changes over time, and a result only says
something about the exact code that played. A version's code is therefore never edited.

Replays are saved with their match (gzipped, about 17 KB for a full game). The seed, config and
both versions' code are often enough to play a match again, but not always: a turn that timed
out, or a bot that isn't deterministic, can go differently the second time.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import Any, NamedTuple

from arena.engine.state import GameConfig
from arena.match import MatchOutcome

MAX_ERROR_CHARS = 500
UNKNOWN_COST = 0.05  # dollars to assume for a request whose cost we never learned

# STRICT makes SQLite enforce the column types, which it otherwise doesn't.
#
# Each entry upgrades a database by one version. To change the tables, add an entry; never edit
# an old one, because existing databases have already run it.
MIGRATIONS = [
    """
CREATE TABLE bots (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    author     TEXT NOT NULL,           -- 'human', or the model that writes this bot
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE bot_versions (
    id         INTEGER PRIMARY KEY,
    bot_id     INTEGER NOT NULL REFERENCES bots(id),
    number     INTEGER NOT NULL,        -- 1, 2, 3... within each bot
    code       TEXT NOT NULL,
    code_hash  TEXT NOT NULL,
    parent_id  INTEGER REFERENCES bot_versions(id),
    notes      TEXT NOT NULL,           -- why this version was written
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (bot_id, number),
    UNIQUE (bot_id, code_hash)
) STRICT;

CREATE TABLE matches (
    id         INTEGER PRIMARY KEY,
    season     INTEGER NOT NULL,
    version0   INTEGER NOT NULL REFERENCES bot_versions(id),  -- played as player 0
    version1   INTEGER NOT NULL REFERENCES bot_versions(id),
    seed       INTEGER NOT NULL,
    config     TEXT NOT NULL,           -- the GameConfig, as JSON
    turns      INTEGER NOT NULL,        -- fewer than max_turns if someone forfeited
    score0     INTEGER NOT NULL,
    score1     INTEGER NOT NULL,
    winner     INTEGER CHECK (winner IN (0, 1)),              -- NULL is a draw
    forfeit0   INTEGER NOT NULL CHECK (forfeit0 IN (0, 1)),
    forfeit1   INTEGER NOT NULL CHECK (forfeit1 IN (0, 1)),
    errors0    INTEGER NOT NULL,        -- turns this bot crashed or was too slow
    errors1    INTEGER NOT NULL,
    last_error0 TEXT,
    last_error1 TEXT,
    replay     BLOB,                    -- gzipped JSON, or NULL if it wasn't kept
    played_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (version0 <> version1),
    UNIQUE (season, version0, version1, seed)  -- a retried match can't be counted twice
) STRICT;

CREATE TABLE ratings (
    season     INTEGER NOT NULL,
    version_id INTEGER NOT NULL REFERENCES bot_versions(id),
    mu         REAL NOT NULL,           -- estimated skill
    sigma      REAL NOT NULL CHECK (sigma > 0),               -- how unsure we are
    games      INTEGER NOT NULL,
    PRIMARY KEY (season, version_id)
) STRICT;
""",
    """
CREATE TABLE llm_calls (
    id            INTEGER PRIMARY KEY,
    model         TEXT NOT NULL,
    task          TEXT NOT NULL,        -- what the request was for
    status        TEXT NOT NULL CHECK (status IN ('started', 'ok', 'failed')),
    error         TEXT,
    input_tokens  INTEGER,
    output_tokens INTEGER,
    cost          REAL,                 -- US dollars, or NULL if we never found out
    seconds       REAL,
    called_at     TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP     -- UTC
) STRICT;
CREATE INDEX llm_calls_by_time ON llm_calls (called_at);
""",
    """
CREATE TABLE verdicts (                 -- was a new version good enough to replace its parent?
    version_id INTEGER PRIMARY KEY REFERENCES bot_versions(id),
    accepted   INTEGER NOT NULL CHECK (accepted IN (0, 1)),
    reason     TEXT NOT NULL,           -- also shown to the model that wrote it
    wins       INTEGER NOT NULL,        -- against the parent
    losses     INTEGER NOT NULL,
    draws      INTEGER NOT NULL,
    better     INTEGER NOT NULL,        -- games against others that only the new version won
    worse      INTEGER NOT NULL,        -- games against others that only the parent won
    judged_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;
""",
    """
CREATE TABLE evolutions (
    id          INTEGER PRIMARY KEY,
    generations INTEGER NOT NULL,
    started_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE evolution_bots (           -- who takes part, as they were at the start
    evolution_id INTEGER NOT NULL REFERENCES evolutions(id),
    version_id   INTEGER NOT NULL REFERENCES bot_versions(id),
    evolves      INTEGER NOT NULL CHECK (evolves IN (0, 1)),  -- 0: only plays against them
    PRIMARY KEY (evolution_id, version_id)
) STRICT;

CREATE TABLE evolution_seasons (        -- finished seasons only
    evolution_id INTEGER NOT NULL REFERENCES evolutions(id),
    generation   INTEGER NOT NULL,
    season       INTEGER NOT NULL,
    PRIMARY KEY (evolution_id, generation)
) STRICT;

CREATE TABLE evolution_steps (          -- one rewrite of one bot
    evolution_id INTEGER NOT NULL REFERENCES evolutions(id),
    generation   INTEGER NOT NULL,
    bot          TEXT NOT NULL REFERENCES bots(name),
    version_id   INTEGER REFERENCES bot_versions(id),
    problem      TEXT,                  -- why there is no new version
    PRIMARY KEY (evolution_id, generation, bot),
    CHECK ((version_id IS NULL) <> (problem IS NULL))
) STRICT;
""",
]


@dataclass(frozen=True)
class BotVersion:
    id: int
    bot: str
    author: str
    number: int
    code: str
    parent_id: int | None
    notes: str


@dataclass(frozen=True)
class MatchRecord:
    id: int
    season: int
    versions: tuple[int, int]
    seed: int
    config: GameConfig
    turns: int
    scores: tuple[int, int]
    winner: int | None  # 0, 1, or None for a draw
    forfeits: tuple[int, ...]
    errors: tuple[int, int]
    last_error: tuple[str | None, str | None]
    has_replay: bool


class Rating(NamedTuple):
    mu: float  # estimated skill; everyone starts at 25
    sigma: float  # how unsure we are; shrinks with every game
    games: int

    @property
    def score(self) -> float:
        """A cautious estimate: the real skill is very likely higher than this. Ranking by
        it means a bot must prove itself over many games to reach the top."""
        return self.mu - 3 * self.sigma


class Verdict(NamedTuple):
    """Whether a new version replaces its parent, and the results that decided it."""

    accepted: bool
    reason: str
    wins: int  # against the parent
    losses: int
    draws: int
    better: int  # games against other bots that only the new version won
    worse: int  # games against other bots that only the parent won


@dataclass(frozen=True)
class Evolution:
    id: int
    generations: int
    bots: tuple[str, ...]  # the ones that evolve
    field: tuple[int, ...]  # version ids of the ones that stay the same


class Step(NamedTuple):
    """What one generation brought for one bot: a new version, or the reason there is none."""

    version_id: int | None
    problem: str | None


@dataclass(frozen=True)
class CallRecord:
    """One request to a language model."""

    id: int
    model: str
    task: str
    status: str  # "ok", "failed", or "started" if the program stopped before the reply came
    error: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost: float | None
    seconds: float | None


class Store:
    """All reads and writes go through here, so no other module contains SQL.

    Use it from one thread, as `with Store(path) as store:`.
    """

    def __init__(self, path: str | Path) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # autocommit=True: transactions start only where we say so, in _transaction().
        self._db = sqlite3.connect(path, autocommit=True)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA foreign_keys = ON")  # off by default in SQLite
            self._db.execute("PRAGMA journal_mode = WAL")  # others can read while we write
            self._create_tables()
        except BaseException:
            self._db.close()
            raise

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._db.close()

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """Everything inside happens completely or not at all."""
        self._db.execute("BEGIN IMMEDIATE")  # take the write lock before reading anything
        try:
            yield
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def _create_tables(self) -> None:
        with self._transaction():
            found = self._db.execute("PRAGMA user_version").fetchone()[0]
            if found > len(MIGRATIONS):
                raise ValueError(
                    f"database has schema {found}, but this code only knows {len(MIGRATIONS)}"
                )
            for migration in MIGRATIONS[found:]:
                for statement in migration.split(";\n"):
                    self._db.execute(statement)
            self._db.execute(f"PRAGMA user_version = {len(MIGRATIONS)}")

    # --- bots and versions ------------------------------------------------------------------

    def add_version(
        self,
        bot: str,
        code: str,
        author: str = "human",
        parent_id: int | None = None,
        notes: str = "",
    ) -> BotVersion:
        """Save a new version of a bot, creating the bot if its name is new.

        If this bot already has a version with exactly this code, that one is returned, so
        registering the same file again changes nothing.
        """
        code_hash = hashlib.sha256(code.encode()).hexdigest()
        with self._transaction():
            self._db.execute(
                "INSERT INTO bots (name, author) VALUES (?, ?) ON CONFLICT (name) DO NOTHING",
                (bot, author),
            )
            row = self._db.execute("SELECT id, author FROM bots WHERE name = ?", (bot,)).fetchone()
            if row["author"] != author:
                raise ValueError(f"bot {bot!r} belongs to {row['author']!r}, not {author!r}")
            bot_id = row["id"]
            existing = self._db.execute(
                "SELECT id FROM bot_versions WHERE bot_id = ? AND code_hash = ?",
                (bot_id, code_hash),
            ).fetchone()
            if existing:
                version_id = existing["id"]
            else:
                version_id = self._db.execute(
                    """INSERT INTO bot_versions (bot_id, number, code, code_hash, parent_id, notes)
                       SELECT ?, COALESCE(MAX(number), 0) + 1, ?, ?, ?, ?
                       FROM bot_versions WHERE bot_id = ?""",
                    (bot_id, code, code_hash, parent_id, notes, bot_id),
                ).lastrowid
        return self.version(version_id)

    def version(self, version_id: int) -> BotVersion:
        found = self._versions("WHERE v.id = ?", version_id)
        if not found:
            raise KeyError(f"no bot version with id {version_id}")
        return found[0]

    def unused_name(self, prefix: str) -> str:
        """A name for a new bot: the prefix and the first number that is still free."""
        taken = {row["name"] for row in self._db.execute("SELECT name FROM bots")}
        return next(name for n in count(1) if (name := f"{prefix}-{n}") not in taken)

    def versions(self, bot: str) -> list[BotVersion]:
        """Every version of one bot, oldest first."""
        return self._versions("WHERE b.name = ? ORDER BY v.number", bot)

    def current(self, bot: str) -> BotVersion | None:
        """The version that plays for this bot: the newest one that proved itself.

        A version made from another one has to be accepted first. One without a parent, like a
        file you edited yourself, counts straight away.
        """
        verdicts = self.verdicts(bot)
        proven = [
            version
            for version in self.versions(bot)
            if version.parent_id is None
            or (version.id in verdicts and verdicts[version.id].accepted)
        ]
        return proven[-1] if proven else None

    def save_verdict(self, version_id: int, verdict: Verdict) -> None:
        self._db.execute(
            """INSERT INTO verdicts
               (version_id, accepted, reason, wins, losses, draws, better, worse)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (version_id, *verdict),
        )

    def verdicts(self, bot: str) -> dict[int, Verdict]:
        """Version id -> verdict, for the versions of this bot that were judged."""
        rows = self._db.execute(
            """SELECT d.* FROM verdicts d JOIN bot_versions v ON v.id = d.version_id
               JOIN bots b ON b.id = v.bot_id WHERE b.name = ?""",
            (bot,),
        )
        return {
            row["version_id"]: Verdict(
                bool(row["accepted"]), *(row[name] for name in Verdict._fields[1:])
            )
            for row in rows
        }

    def _versions(self, where: str, value: Any) -> list[BotVersion]:
        rows = self._db.execute(
            f"""SELECT v.id, b.name AS bot, b.author, v.number, v.code, v.parent_id, v.notes
                FROM bot_versions v JOIN bots b ON b.id = v.bot_id {where}""",
            (value,),
        )
        return [BotVersion(**row) for row in rows]

    # --- matches ----------------------------------------------------------------------------

    def next_season(self) -> int:
        """The first season number with no matches yet."""
        return self._db.execute("SELECT COALESCE(MAX(season), 0) + 1 FROM matches").fetchone()[0]

    def record_match(
        self,
        season: int,
        versions: tuple[int, int],
        outcome: MatchOutcome,
        keep_replay: bool = True,
    ) -> int:
        """Save a finished match and return its id. versions[0] played as player 0."""
        replay = outcome.replay
        packed = gzip.compress(json.dumps(replay).encode()) if keep_replay else None
        result = outcome.result
        with self._transaction():
            match_id = self._db.execute(
                """INSERT INTO matches (season, version0, version1, seed, config, turns,
                                        score0, score1, winner, forfeit0, forfeit1,
                                        errors0, errors1, last_error0, last_error1, replay)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    season,
                    *versions,
                    replay["seed"],
                    json.dumps(replay["config"]),
                    len(replay["turns"]),
                    *result.scores,
                    result.winner,
                    int(0 in result.forfeits),
                    int(1 in result.forfeits),
                    *outcome.errors,
                    *(_clean(error) for error in outcome.last_error),
                    packed,
                ),
            ).lastrowid
        assert match_id is not None
        return match_id

    def matches(self, season: int) -> list[MatchRecord]:
        """Every match of a season, in the order they were saved."""
        rows = self._db.execute(
            """SELECT id, season, version0, version1, seed, config, turns, score0, score1, winner,
                      forfeit0, forfeit1, errors0, errors1, last_error0, last_error1,
                      replay IS NOT NULL AS has_replay
               FROM matches WHERE season = ? ORDER BY id""",
            (season,),
        )
        return [
            MatchRecord(
                id=r["id"],
                season=r["season"],
                versions=(r["version0"], r["version1"]),
                seed=r["seed"],
                config=GameConfig(**json.loads(r["config"])),
                turns=r["turns"],
                scores=(r["score0"], r["score1"]),
                winner=r["winner"],
                forfeits=tuple(p for p in (0, 1) if r[f"forfeit{p}"]),
                errors=(r["errors0"], r["errors1"]),
                last_error=(r["last_error0"], r["last_error1"]),
                has_replay=bool(r["has_replay"]),
            )
            for r in rows
        ]

    def replay(self, match_id: int) -> dict[str, Any] | None:
        """The saved replay, or None if it wasn't kept."""
        row = self._db.execute("SELECT replay FROM matches WHERE id = ?", (match_id,)).fetchone()
        if row is None:
            raise KeyError(f"no match with id {match_id}")
        return json.loads(gzip.decompress(row["replay"])) if row["replay"] else None

    # --- ratings ----------------------------------------------------------------------------

    def save_ratings(self, season: int, ratings: Mapping[int, Rating]) -> None:
        """Replace a season's ratings. `ratings` maps version id -> Rating."""
        with self._transaction():
            self._db.execute("DELETE FROM ratings WHERE season = ?", (season,))
            self._db.executemany(
                "INSERT INTO ratings (season, version_id, mu, sigma, games) VALUES (?, ?, ?, ?, ?)",
                [(season, version_id, *rating) for version_id, rating in ratings.items()],
            )

    def last_rated_season(self) -> int | None:
        """The newest season that was finished, or None. Only finished seasons have ratings."""
        return self._db.execute("SELECT MAX(season) FROM ratings").fetchone()[0]

    def ratings(self, season: int) -> dict[int, Rating]:
        rows = self._db.execute(
            "SELECT version_id, mu, sigma, games FROM ratings WHERE season = ? ORDER BY version_id",
            (season,),
        )
        return {r["version_id"]: Rating(r["mu"], r["sigma"], r["games"]) for r in rows}

    # --- evolution runs ---------------------------------------------------------------------

    def start_evolution(
        self, bots: Sequence[BotVersion], field: Sequence[BotVersion], generations: int
    ) -> Evolution:
        with self._transaction():
            run_id = self._db.execute(
                "INSERT INTO evolutions (generations) VALUES (?)", (generations,)
            ).lastrowid
            self._db.executemany(
                "INSERT INTO evolution_bots (evolution_id, version_id, evolves) VALUES (?, ?, ?)",
                [(run_id, v.id, 1) for v in bots] + [(run_id, v.id, 0) for v in field],
            )
        run = self.last_evolution()
        assert run is not None
        return run

    def last_evolution(self) -> Evolution | None:
        run = self._db.execute("SELECT * FROM evolutions ORDER BY id DESC LIMIT 1").fetchone()
        if run is None:
            return None
        members = self._db.execute(
            """SELECT e.version_id, e.evolves, b.name FROM evolution_bots e
               JOIN bot_versions v ON v.id = e.version_id JOIN bots b ON b.id = v.bot_id
               WHERE e.evolution_id = ? ORDER BY e.version_id""",
            (run["id"],),
        ).fetchall()
        return Evolution(
            id=run["id"],
            generations=run["generations"],
            bots=tuple(m["name"] for m in members if m["evolves"]),
            field=tuple(m["version_id"] for m in members if not m["evolves"]),
        )

    def save_evolution_season(self, run_id: int, generation: int, season: int) -> None:
        self._db.execute(
            "INSERT INTO evolution_seasons (evolution_id, generation, season) VALUES (?, ?, ?)",
            (run_id, generation, season),
        )

    def evolution_season(self, run_id: int, generation: int) -> int | None:
        row = self._db.execute(
            "SELECT season FROM evolution_seasons WHERE evolution_id = ? AND generation = ?",
            (run_id, generation),
        ).fetchone()
        return row["season"] if row else None

    def save_step(self, run_id: int, generation: int, bot: str, step: Step) -> None:
        self._db.execute(
            """INSERT INTO evolution_steps (evolution_id, generation, bot, version_id, problem)
               VALUES (?, ?, ?, ?, ?)""",
            (run_id, generation, bot, *step),
        )

    def steps(self, run_id: int) -> dict[tuple[int, str], Step]:
        """(generation, bot) -> what happened. Steps that weren't reached yet are missing."""
        rows = self._db.execute("SELECT * FROM evolution_steps WHERE evolution_id = ?", (run_id,))
        return {(r["generation"], r["bot"]): Step(r["version_id"], r["problem"]) for r in rows}

    # --- requests to language models --------------------------------------------------------

    def start_call(self, model: str, task: str) -> int:
        """Log a request that is about to be sent, and return its id for finish_call()."""
        call_id = self._db.execute(
            "INSERT INTO llm_calls (model, task, status) VALUES (?, ?, 'started')", (model, task)
        ).lastrowid
        assert call_id is not None
        return call_id

    def finish_call(
        self,
        call_id: int,
        seconds: float,
        cost: float | None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        error: str | None = None,
    ) -> None:
        """Fill in how a request went. Giving an error marks it as failed."""
        self._db.execute(
            """UPDATE llm_calls SET status = ?, error = ?, input_tokens = ?, output_tokens = ?,
                                    cost = ?, seconds = ? WHERE id = ?""",
            (
                "failed" if error is not None else "ok",
                _clean(error),
                input_tokens,
                output_tokens,
                cost,
                seconds,
                call_id,
            ),
        )

    def spent_today(self) -> float:
        """US dollars since midnight UTC. A request with an unknown cost counts as UNKNOWN_COST."""
        return self._db.execute(
            "SELECT TOTAL(COALESCE(cost, ?)) FROM llm_calls WHERE called_at >= date('now')",
            (UNKNOWN_COST,),
        ).fetchone()[0]

    def calls(self) -> list[CallRecord]:
        """Every request, oldest first."""
        rows = self._db.execute(
            """SELECT id, model, task, status, error, input_tokens, output_tokens, cost, seconds
               FROM llm_calls ORDER BY id"""
        )
        return [CallRecord(**row) for row in rows]


def _clean(error: str | None) -> str | None:
    """Error text can come from a bot, so it can be huge or contain characters that SQLite
    refuses to store. A hostile bot must not be able to stop its own loss being saved."""
    if error is None:
        return None
    return error[:MAX_ERROR_CHARS].encode("utf-8", "replace").decode()
