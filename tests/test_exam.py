"""The exam. Only the last test plays real matches, in the sandbox."""

from pathlib import Path

import pytest

from arena import cli
from arena.engine.rules import GameResult
from arena.engine.state import GameConfig
from arena.match import MatchOutcome
from arena.tournament import exam, gate
from arena.tournament.exam import ExamResult, take_exam
from arena.tournament.store import Store, Verdict

BOTS_DIR = Path(__file__).parent.parent / "bots"


@pytest.mark.parametrize(
    ("better", "worse", "chance"),
    [(0, 0, 1.0), (5, 5, 1.0), (15, 10, 0.424), (11, 27, 0.014), (27, 11, 0.014), (6, 0, 0.031)],
)
def test_chance(better, worse, chance):
    assert ExamResult(120, 0, 0, better, worse).chance == pytest.approx(chance, abs=0.0005)


@pytest.fixture
def played(monkeypatch):
    """Matches where the higher version id wins, except that nobody beats "boss"."""
    jobs = []

    def fake(requested, workers=None, config=None):
        for job in requested:
            jobs.append(job)
            names = [v.bot for v in job.versions]
            ids = [v.id for v in job.versions]
            winner = names.index("boss") if "boss" in names else ids.index(max(ids))
            yield job, MatchOutcome(GameResult((0, 0), winner), [0, 0], [None, None], {})

    monkeypatch.setattr(gate, "play_all", fake)
    return jobs


@pytest.fixture
def run(tmp_path):
    """A finished run in which a's v2 was kept, b's v2 rejected, and two bots were held out."""
    path = tmp_path / "arena.db"
    with Store(path) as store:
        a1, b1 = (store.add_version(name, name, author="m") for name in "ab")
        easy, boss = (store.add_version(name, name) for name in ("easy", "boss"))
        store.start_evolution([a1, b1], [], 1, held_out=[easy, boss])
        for parent, accepted in ((a1, True), (b1, False)):
            new = store.add_version(parent.bot, parent.bot + "2", "m", parent.id)
            store.save_verdict(new.id, Verdict(accepted, "x", 1, 1, 1, 1, 1))
    return path


def test_both_versions_play_the_same_games(played, run):
    with Store(run) as store:
        old, new = store.versions("a")
        opponents = [store.version(i) for i in store.last_evolution().held_out]
        results = take_exam(old, new, opponents, seeds=3)
        assert results[opponents[0].id] == ExamResult(6, 0, 6, 6, 0)  # easy: v1 lost, v2 won
        assert results[opponents[1].id] == ExamResult(6, 0, 0, 0, 0)  # boss
        games = [
            {(j.versions.index(v), j.seed) for j in played if v in j.versions} for v in (old, new)
        ]
        assert games[0] == games[1] and len(games[0]) == 6
        with pytest.raises(ValueError, match="two different versions"):
            take_exam(old, old, opponents)


def test_exam_maps_are_used_nowhere_else():
    last_gate_seed = gate.FIRST_SEED + 1_000_000 * gate.SEEDS_PER_VERSION
    assert last_gate_seed < exam.FIRST_SEED  # even after a million versions


def test_the_command(played, run, capsys):
    def command(*args):
        code = cli.main(["exam", *args, "--db", str(run)])
        return code, *capsys.readouterr()

    code, out, _ = command("--seeds", "3")
    assert code == 0
    assert "against easy, boss" in out and "a: v1 -> v2" in out
    assert "all: won 0 -> 6 of 12" in out
    assert "stronger: 6 games turned into wins, 0 into" in out
    assert "b: still v1" in out
    command("a", "--seeds", "3")  # taking it again replaces the result
    with Store(run) as store:
        rows = store._db.execute("SELECT games, old_wins, new_wins FROM exams").fetchall()
    assert [tuple(row) for row in rows] == [(6, 0, 6), (6, 0, 0)]
    assert command("nobody")[0] == 2


def test_an_exam_needs_bots_that_were_held_out(tmp_path, capsys):
    path = tmp_path / "arena.db"
    with Store(path) as store:
        bot = store.add_version("a", "a", author="m")
    assert cli.main(["exam", "--db", str(path)]) == 2
    with Store(path) as store:
        store.start_evolution([bot], [], 1)
    assert cli.main(["exam", "--db", str(path)]) == 2
    err = capsys.readouterr().err
    assert "no evolution run" in err and "no bots were held out" in err


def test_with_real_matches():
    with Store(":memory:") as store:
        rand, greedy, trio = (
            store.add_version(name, (BOTS_DIR / f"{name}_bot.py").read_text())
            for name in ("random", "greedy", "trio")
        )
        config = GameConfig(width=12, height=12, max_turns=60)
        (result,) = take_exam(rand, greedy, [trio], seeds=2, config=config).values()
    assert result.games == 4 and result.new_wins > result.old_wins
