import sqlite3
from pathlib import Path

import pytest

from arena.engine.state import GameConfig
from arena.match import load_bot, run_match
from arena.replay import verify_replay
from arena.tournament.store import MAX_ERROR_CHARS, Rating, Store

BOTS_DIR = Path(__file__).parent.parent / "bots"
SMALL = GameConfig(width=10, height=10, max_turns=40)


def do_nothing(obs):
    return {}


def always_east(obs):
    me = obs["player"]
    return {"moves": {str(u["id"]): "E" for u in obs["units"] if u["owner"] == me}}


def fails_with(message):
    def bot(obs):
        raise RuntimeError(message)

    return bot


@pytest.fixture
def store():
    with Store(":memory:") as s:
        yield s


@pytest.fixture
def pair(store):
    """The ids of two versions that can play each other."""
    return store.add_version("a", "code a").id, store.add_version("b", "code b").id


# --- bots and versions ----------------------------------------------------------------------


def test_versions_are_numbered_per_bot(store):
    first = store.add_version("a", "one", notes="start")
    store.add_version("b", "one")  # same code, different bot: allowed
    second = store.add_version("a", "two", parent_id=first.id, notes="build earlier")
    assert [v.number for v in store.versions("a")] == [1, 2]
    assert store.version(second.id) == second
    assert (second.code, second.parent_id, second.notes) == ("two", first.id, "build earlier")
    assert [v.number for v in store.versions("b")] == [1]


def test_adding_the_same_code_again_returns_the_existing_version(store):
    first = store.add_version("a", "one")
    assert store.add_version("a", "one") == first
    assert len(store.versions("a")) == 1


def test_a_bot_keeps_its_author(store):
    store.add_version("a", "one", author="model-x")
    with pytest.raises(ValueError, match="model-x"):
        store.add_version("a", "two", author="model-y")
    assert len(store.versions("a")) == 1


def test_a_failed_add_leaves_nothing_behind(store):
    with pytest.raises(sqlite3.IntegrityError):
        store.add_version("a", "one", author="model-x", parent_id=999)
    # The bot row was inserted before the failure. If it had survived, "a" would now belong
    # to model-x and this would raise.
    assert store.add_version("a", "one", author="human").number == 1


def test_unknown_ids_raise(store):
    with pytest.raises(KeyError):
        store.version(1)
    with pytest.raises(KeyError):
        store.replay(1)


# --- matches --------------------------------------------------------------------------------


def test_match_round_trip(store, pair):
    out = run_match((always_east, do_nothing), seed=5, config=SMALL)
    match_id = store.record_match(1, pair, out)
    (m,) = store.matches(1)
    assert (m.id, m.season, m.versions, m.seed) == (match_id, 1, pair, 5)
    assert (m.config, m.turns) == (SMALL, SMALL.max_turns)
    assert (m.scores, m.winner, m.forfeits) == (out.result.scores, 0, ())
    assert (m.errors, m.last_error) == ((0, 0), (None, None))
    assert store.matches(2) == []


def test_draw_and_forfeit_are_stored(store, pair):
    store.record_match(1, pair, run_match((do_nothing, do_nothing), seed=1, config=SMALL))
    store.record_match(1, pair, run_match((do_nothing, fails_with("x")), seed=2, config=SMALL))
    draw, forfeit = store.matches(1)
    assert (draw.winner, draw.forfeits) == (None, ())
    assert (forfeit.winner, forfeit.forfeits) == (0, (1,))
    assert forfeit.turns < SMALL.max_turns
    assert forfeit.last_error == (None, "x")


@pytest.mark.parametrize("message", ["\ud800", "\x00", "x" * 100_000])
def test_a_hostile_error_message_cannot_stop_the_save(store, pair, message):
    out = run_match((fails_with(message), do_nothing), config=SMALL)
    store.record_match(1, pair, out)
    (m,) = store.matches(1)
    assert m.winner == 1
    assert 0 < len(m.last_error[0]) <= MAX_ERROR_CHARS


def test_replay_is_kept_unless_told_not_to(store, pair):
    out = run_match((always_east, do_nothing), seed=1, config=SMALL)
    without = store.record_match(1, pair, out, keep_replay=False)
    with_replay = store.record_match(2, pair, out)
    assert store.replay(without) is None
    assert not store.matches(1)[0].has_replay
    assert store.matches(2)[0].has_replay
    saved = store.replay(with_replay)
    assert saved == out.replay
    assert verify_replay(saved)


def test_a_match_can_be_played_again_from_the_database(store, tmp_path):
    """The stored seed, config and code really are the ones that were played."""
    paths = [BOTS_DIR / "greedy_bot.py", BOTS_DIR / "random_bot.py"]
    ids = tuple(store.add_version(p.stem, p.read_text()).id for p in paths)
    original = run_match((load_bot(paths[0]), load_bot(paths[1])), seed=9, config=SMALL)
    store.record_match(1, ids, original)

    (m,) = store.matches(1)
    bots = []
    for version_id in m.versions:
        file = tmp_path / f"v{version_id}.py"
        file.write_text(store.version(version_id).code)
        bots.append(load_bot(file))
    again = run_match((bots[0], bots[1]), seed=m.seed, config=m.config)
    assert again.replay["turns"] == original.replay["turns"]
    assert again.result.scores == m.scores


def test_the_same_match_cannot_be_counted_twice(store, pair):
    out = run_match((do_nothing, do_nothing), seed=1, config=SMALL)
    store.record_match(1, pair, out)
    with pytest.raises(sqlite3.IntegrityError):
        store.record_match(1, pair, out)
    store.record_match(1, (pair[1], pair[0]), out)  # sides swapped: a different match
    store.record_match(2, pair, out)  # another season: fine
    assert len(store.matches(1)) == 2


def test_impossible_matches_are_refused(store, pair):
    out = run_match((do_nothing, do_nothing), config=SMALL)
    with pytest.raises(sqlite3.IntegrityError):
        store.record_match(1, (pair[0], pair[0]), out)  # against itself
    with pytest.raises(sqlite3.IntegrityError):
        store.record_match(1, (pair[0], 999), out)  # against a version that doesn't exist
    assert store.matches(1) == []


def test_next_season(store, pair):
    assert store.next_season() == 1
    store.record_match(1, pair, run_match((do_nothing, do_nothing), config=SMALL))
    assert store.next_season() == 2


# --- ratings --------------------------------------------------------------------------------


def test_saving_ratings_replaces_that_season_only(store, pair):
    a, b = pair
    store.save_ratings(1, {a: Rating(25.0, 8.0, 2), b: Rating(20.0, 8.0, 2)})
    store.save_ratings(2, {a: Rating(30.0, 5.0, 9)})
    store.save_ratings(1, {b: Rating(21.0, 7.0, 4)})
    assert store.ratings(1) == {b: Rating(21.0, 7.0, 4)}
    assert store.ratings(2) == {a: Rating(30.0, 5.0, 9)}


def test_a_failed_save_keeps_the_old_ratings(store, pair):
    store.save_ratings(1, {pair[0]: Rating(25.0, 8.0, 2)})
    with pytest.raises(sqlite3.IntegrityError):
        store.save_ratings(1, {pair[1]: Rating(30.0, 5.0, 9), 999: Rating(1.0, 1.0, 1)})
    assert store.ratings(1) == {pair[0]: Rating(25.0, 8.0, 2)}


# --- the file itself ------------------------------------------------------------------------


def test_data_survives_reopening(tmp_path):
    path = tmp_path / "new_folder" / "arena.db"
    with Store(path) as s:
        saved = s.add_version("a", "one")
    with Store(path) as s:
        assert s.versions("a") == [saved]


def test_a_database_from_another_schema_is_refused(tmp_path):
    path = tmp_path / "arena.db"
    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version = 99")
    db.close()
    with pytest.raises(ValueError, match="99"):
        Store(path)


def test_another_connection_can_read_during_a_write(tmp_path):
    path = tmp_path / "arena.db"
    with Store(path) as writer, Store(path) as reader:
        writer.add_version("a", "one")
        with writer._transaction():
            writer._db.execute("UPDATE bots SET name = 'renamed'")
            assert len(reader.versions("a")) == 1  # still sees the last saved state
        assert len(reader.versions("renamed")) == 1
