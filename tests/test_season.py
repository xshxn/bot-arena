from collections import Counter
from pathlib import Path

import pytest

from arena import cli
from arena.engine.state import GameConfig
from arena.match import run_match
from arena.runner.errors import SandboxError
from arena.tournament import season as season_module
from arena.tournament.season import round_robin, run_season, seeds_needed, standings
from arena.tournament.store import Rating, Store

BOTS_DIR = Path(__file__).parent.parent / "bots"
TINY = GameConfig(width=10, height=10, max_turns=20)


@pytest.fixture
def store():
    with Store(":memory:") as s:
        yield s


@pytest.fixture
def three(store):
    """Registered in order of strength: each fake bot beats everyone after it."""
    return [store.add_version(name, name) for name in ("best", "middle", "worst")]


def do_nothing(obs):
    return {}


def always_east(obs):
    me = obs["player"]
    return {"moves": {str(u["id"]): "E" for u in obs["units"] if u["owner"] == me}}


def fake_play_all(jobs, workers=None, config=None):
    """Plays without Docker: the version with the lower id always wins."""
    for job in jobs:
        first_wins = job.versions[0].id < job.versions[1].id
        bots = (always_east, do_nothing) if first_wins else (do_nothing, always_east)
        yield job, run_match(bots, seed=job.seed, config=TINY)


@pytest.fixture
def without_docker(monkeypatch):
    monkeypatch.setattr(season_module, "play_all", fake_play_all)


# --- who plays whom -------------------------------------------------------------------------


def test_everyone_meets_everyone_equally_on_both_sides(three):
    jobs = round_robin(three, seeds=[1, 2])
    pairs = Counter((job.versions[0].bot, job.versions[1].bot) for job in jobs)
    assert len(pairs) == 6  # 3 pairs, and each in both orders
    assert set(pairs.values()) == {2}  # once per seed
    assert len(set(jobs)) == len(jobs)


def test_a_season_needs_two_different_bots(three):
    with pytest.raises(ValueError, match="at least two"):
        round_robin(three[:1], [1])
    with pytest.raises(ValueError, match="twice"):
        round_robin([three[0], three[0]], [1])


@pytest.mark.parametrize(
    ("bots", "matches", "expected"),
    [(10, 500, 6), (10, 1, 1), (2, 500, 250), (1, 500, 1), (0, 500, 1)],
)
def test_seeds_needed(bots, matches, expected):
    assert seeds_needed(bots, matches) == expected


def test_with_a_focus_the_others_do_not_play_each_other(three):
    best, middle, worst = three
    jobs = round_robin(three, [1], focus=[worst])
    assert {frozenset(j.versions) for j in jobs} == {
        frozenset(p) for p in ((best, worst), (middle, worst))
    }
    assert len(jobs) == 4
    for bots, focus in ((3, 1), (16, 4), (5, 5)):
        assert seeds_needed(bots, 1000, focus) == round(
            1000 / (bots * (bots - 1) - (bots - focus) * (bots - focus - 1))
        )


# --- running a season -----------------------------------------------------------------------


def test_season_saves_matches_ratings_and_standings(store, three, without_docker):
    progress = []
    number = run_season(store, three, 12, on_progress=lambda *p: progress.append(p))
    assert number == 1
    assert len(store.matches(1)) == 12
    assert progress[0] == (0, 12) and progress[-1] == (12, 12)

    table = standings(store, 1)
    assert [s.version.bot for s in table] == ["best", "middle", "worst"]
    assert [(s.wins, s.draws, s.losses) for s in table] == [(8, 0, 0), (4, 0, 4), (0, 0, 8)]
    assert all(s.rating.games == 8 and s.forfeits == s.errors == 0 for s in table)


def test_the_next_season_plays_new_games(store, three, without_docker):
    assert [run_season(store, three, 12) for _ in range(2)] == [1, 2]
    assert not {m.seed for m in store.matches(1)} & {m.seed for m in store.matches(2)}


def test_a_season_cut_short_keeps_its_matches_but_gets_no_ratings(store, three, monkeypatch):
    run = fake_play_all

    def breaks_after_four(jobs, workers=None, config=None):
        yield from run(jobs[:4])
        raise SandboxError("Docker is down")

    monkeypatch.setattr(season_module, "play_all", run)
    run_season(store, three, 6)
    monkeypatch.setattr(season_module, "play_all", breaks_after_four)
    with pytest.raises(SandboxError):
        run_season(store, three, 6)
    assert len(store.matches(2)) == 4
    assert store.ratings(2) == {}
    assert store.last_rated_season() == 1  # the leaderboard still shows the finished one
    assert store.next_season() == 3


def test_last_rated_season(store, three):
    assert store.last_rated_season() is None
    store.save_ratings(4, {three[0].id: Rating(25.0, 8.0, 1)})
    assert store.last_rated_season() == 4


# --- the commands ---------------------------------------------------------------------------


def test_season_and_leaderboard_commands(tmp_path, monkeypatch, without_docker, capsys):
    db = str(tmp_path / "arena.db")
    files = [str(BOTS_DIR / f"{name}_bot.py") for name in ("greedy", "random")]
    assert cli.main(["season", *files, "--matches", "4", "--db", db]) == 0
    printed = capsys.readouterr().out
    assert "4/4" in printed and "season 1" in printed
    assert printed.index("greedy_bot") < printed.index("random_bot")

    assert cli.main(["leaderboard", "--db", db]) == 0
    assert "greedy_bot v1" in capsys.readouterr().out


def test_editing_a_bot_enters_it_as_a_new_version(tmp_path, without_docker, capsys):
    db = str(tmp_path / "arena.db")
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    a.write_text("1")
    b.write_text("1")
    cli.main(["season", str(a), str(b), "--matches", "2", "--db", db])
    a.write_text("2")
    cli.main(["season", str(a), str(b), "--matches", "2", "--db", db])
    capsys.readouterr()
    cli.main(["leaderboard", "--db", db])
    printed = capsys.readouterr().out
    assert "a v2" in printed and "b v1" in printed


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["leaderboard"], "no finished season"),
        (["leaderboard", "--season", "7"], "no finished season 7"),
        (["season", "missing_bot.py", "other.py"], "missing_bot.py"),
        (["season", str(BOTS_DIR / "greedy_bot.py")], "at least two"),
    ],
)
def test_mistakes_get_a_clear_message(tmp_path, capsys, arguments, message):
    assert cli.main([*arguments, "--db", str(tmp_path / "arena.db")]) == 2
    assert message in capsys.readouterr().err


def test_ctrl_c_says_what_was_saved(tmp_path, monkeypatch, capsys):
    def interrupted(jobs, workers=None, config=None):
        yield from fake_play_all(jobs[:1])
        raise KeyboardInterrupt

    monkeypatch.setattr(season_module, "play_all", interrupted)
    files = [str(BOTS_DIR / f"{name}_bot.py") for name in ("greedy", "random")]
    db = str(tmp_path / "arena.db")
    assert cli.main(["season", *files, "--matches", "2", "--db", db]) == 130
    assert "stopped" in capsys.readouterr().err
    with Store(db) as store:
        assert len(store.matches(1)) == 1


def test_a_real_season_in_the_sandbox(store):
    bots = [
        store.add_version(n, (BOTS_DIR / f"{n}_bot.py").read_text()) for n in ("greedy", "trio")
    ]
    run_season(store, bots, matches=2, workers=1, config=TINY)
    table = standings(store, 1)
    assert sorted(s.version.bot for s in table) == ["greedy", "trio"]
    assert all(s.rating.games == 2 for s in table)
