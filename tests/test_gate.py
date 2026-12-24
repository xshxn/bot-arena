"""Most tests replace the matches with prepared results, so they need no Docker."""

import random
from pathlib import Path

import pytest

from arena.engine.rules import GameResult
from arena.engine.state import GameConfig
from arena.match import MatchOutcome
from arena.runner.errors import SandboxError
from arena.tournament import gate
from arena.tournament.gate import judge_version, other_bots, wins_needed
from arena.tournament.store import BotVersion, Rating, Store, Verdict

BOTS_DIR = Path(__file__).parent.parent / "bots"
OLD = BotVersion(1, "mine", "m", 1, "old", None, "")
NEW = BotVersion(2, "mine", "m", 2, "new", 1, "")
OTHERS = [BotVersion(i, f"other-{i}", "human", 1, str(i), None, "") for i in range(3, 8)]


# --- the statistics -------------------------------------------------------------------------


@pytest.mark.parametrize(("matches", "wins"), [(100, 59), (60, 37), (40, 26), (5, 5)])
def test_wins_needed(matches, wins):
    assert wins_needed(matches) == wins


@pytest.mark.parametrize("matches", range(5))
def test_a_handful_of_matches_can_never_convince(matches):
    assert wins_needed(matches) > matches


def test_luck_alone_rarely_passes():
    rng = random.Random(1)
    passed = sum(rng.binomialvariate(100, 0.5) >= wins_needed(100) for _ in range(20_000))
    assert 0.03 < passed / 20_000 < 0.05


# --- the decision ---------------------------------------------------------------------------


@pytest.fixture
def play(monkeypatch):
    """play(decide) replaces the matches: decide(job) returns the winning version, or None."""
    jobs = []

    def use(decide):
        def fake(requested, workers=None, config=None):
            requested = list(requested)
            jobs.extend(requested)
            for job in reversed(requested):  # matches finish in any order
                version = decide(job)
                winner = None if version is None else job.versions.index(version)
                result = GameResult((0, 0), winner)
                yield job, MatchOutcome(result, [0, 0], [None, None], {})

        monkeypatch.setattr(gate, "play_all", fake)
        return jobs

    return use


def duel(new_wins, draws=0, field=lambda job: None):
    """The new version wins this many of its 100 matches against the old one."""
    count = iter(range(100))

    def decide(job):
        if {OLD, NEW} != set(job.versions):
            return field(job)
        n = next(count)
        return NEW if n < new_wins else None if n < new_wins + draws else OLD

    return decide


def test_too_few_wins_are_rejected_without_playing_the_others(play):
    jobs = play(duel(58))
    verdict = judge_version(OLD, NEW, OTHERS)
    assert not verdict.accepted
    assert (verdict.wins, verdict.losses, verdict.draws) == (58, 42, 0)
    assert "won 58 and lost 42 of 100 matches against v1; it needed 59 wins" in verdict.reason
    assert len(jobs) == 100


def test_enough_wins_are_accepted(play):
    jobs = play(duel(59))
    verdict = judge_version(OLD, NEW, OTHERS)
    assert verdict.accepted and (verdict.better, verdict.worse) == (0, 0)
    assert len(jobs) == 100 + 200


def test_draws_are_left_out_of_the_count(play):
    play(duel(26, draws=60))  # 26 of the 40 matches that had a winner
    assert judge_version(OLD, NEW, []).accepted
    play(duel(25, draws=60))
    assert not judge_version(OLD, NEW, []).accepted
    play(duel(0, draws=100))
    assert not judge_version(OLD, NEW, []).accepted


def version_in(job):
    return next(v for v in job.versions if v in (OLD, NEW))


def test_beating_only_itself_is_not_enough(play):
    # The old version beats everyone; the new one loses to other-3 (20 of the 100 games).
    def field(job):
        lost = version_in(job) == NEW and OTHERS[0] in job.versions
        return OTHERS[0] if lost else version_in(job)

    play(duel(90, field=field))
    verdict = judge_version(OLD, NEW, OTHERS)
    assert not verdict.accepted
    assert (verdict.better, verdict.worse) == (0, 20)
    assert "but in the same 100 matches" in verdict.reason
    assert "failed to win 20 that v1 won" in verdict.reason


def test_small_differences_against_others_are_put_down_to_luck(play):
    # 10 games change for the worse and 10 for the better.
    def field(job):
        me = version_in(job)
        for other, winner in ((OTHERS[0], OLD), (OTHERS[1], NEW)):
            if other in job.versions and job.versions[0] == me:
                return me if me == winner else other
        return me

    play(duel(90, field=field))
    verdict = judge_version(OLD, NEW, OTHERS)
    assert verdict.accepted and (verdict.better, verdict.worse) == (10, 10)


def better_and_worse(better, worse):
    """The new version wins `better` games that the old one loses, and the other way round."""
    seen = {OLD: iter(range(10_000)), NEW: iter(range(10_000))}

    def field(job):
        me = version_in(job)
        other = next(v for v in job.versions if v != me)
        n = next(seen[me])  # both versions play the same games in the same order
        if n < better:
            return me if me == NEW else other
        if n < better + worse:
            return me if me == OLD else other
        return me

    return field


@pytest.mark.parametrize(
    ("better", "worse", "normal", "strict"),
    [(20, 5, True, True), (10, 10, True, False), (4, 0, True, False), (5, 20, False, False)],
)
def test_the_stricter_check_wants_to_see_progress(play, better, worse, normal, strict):
    for must_improve, accepted in ((False, normal), (True, strict)):
        play(duel(90, field=better_and_worse(better, worse)))
        verdict = judge_version(OLD, NEW, OTHERS, must_improve=must_improve)
        assert (verdict.better, verdict.worse) == (better, worse)
        assert verdict.accepted == accepted
        assert ("isn't clearly better" in verdict.reason) == (must_improve and not accepted)


def test_the_stricter_check_still_needs_the_first_one(play):
    jobs = play(duel(58))
    assert not judge_version(OLD, NEW, OTHERS, must_improve=True).accepted
    assert len(jobs) == 100
    with pytest.raises(ValueError, match="no other bots"):
        judge_version(OLD, NEW, [], must_improve=True)


def test_the_games_are_fair_and_new_for_every_version(play):
    jobs = play(duel(100))
    judge_version(OLD, NEW, OTHERS)
    duels, field = jobs[:100], jobs[100:]
    for seed in {job.seed for job in duels}:
        assert {j.versions for j in duels if j.seed == seed} == {(OLD, NEW), (NEW, OLD)}

    def games(version):
        return {(j.versions.index(version), j.seed) for j in field if version in j.versions}

    assert games(OLD) == games(NEW)

    seeds = {job.seed for job in jobs}
    jobs.clear()
    play(duel(100))
    judge_version(OLD, BotVersion(9, "mine", "m", 3, "newer", 1, ""), [])
    assert seeds.isdisjoint(job.seed for job in jobs)


# --- with real matches ----------------------------------------------------------------------


def test_real_matches(monkeypatch):
    monkeypatch.setattr(gate, "DUEL_MATCHES", 10)
    monkeypatch.setattr(gate, "FIELD_MATCHES", 2)
    config = GameConfig(width=12, height=12, max_turns=40)
    greedy, rand, trio = (
        BotVersion(i, name, "human", 1, (BOTS_DIR / f"{name}_bot.py").read_text(), None, "")
        for i, name in enumerate(("greedy", "random", "trio"), start=1)
    )
    assert judge_version(rand, greedy, [trio], config=config).accepted
    assert not judge_version(greedy, rand, [trio], config=config).accepted


def test_a_docker_problem_is_not_a_verdict(monkeypatch):
    def broken(*args):
        raise SandboxError("Docker is down")

    monkeypatch.setattr(gate, "play_all", broken)
    with pytest.raises(SandboxError):
        judge_version(OLD, NEW, OTHERS)


# --- which version is used ------------------------------------------------------------------


def verdict(accepted, reason="because"):
    return Verdict(accepted, reason, 60, 40, 0, 1, 2)


def test_only_accepted_versions_replace_the_old_one():
    with Store(":memory:") as store:
        assert store.current("mine") is None
        v1 = store.add_version("mine", "a", author="m")
        assert store.current("mine") == v1
        v2 = store.add_version("mine", "b", author="m", parent_id=v1.id)
        assert store.current("mine") == v1  # not judged yet
        store.save_verdict(v2.id, verdict(False))
        assert store.current("mine") == v1
        v3 = store.add_version("mine", "c", author="m", parent_id=v1.id)
        store.save_verdict(v3.id, verdict(True))
        assert store.current("mine") == v3

        assert store.verdicts("mine") == {v2.id: verdict(False), v3.id: verdict(True)}
        assert store.verdicts("other") == {}
        with pytest.raises(Exception, match="UNIQUE"):  # a version is judged once
            store.save_verdict(v2.id, verdict(True))


def test_a_bot_does_not_compete_with_itself_in_the_second_check():
    with Store(":memory:") as store:
        mine = store.add_version("mine", "a", author="m")
        rival = store.add_version("rival", "b")
        store.add_version("absent", "c")
        store.save_ratings(1, {v.id: Rating(25, 8, 1) for v in (mine, rival)})
        assert other_bots(store, 1, "mine") == [rival]
