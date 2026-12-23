from pathlib import Path

import pytest

from arena import cli
from arena.agents.study import (
    BLOCKED,
    EDGE,
    ENEMY_SAME,
    ENEMY_THERE,
    NEW,
    OWN,
    OWN_SAME,
    OWN_THERE,
    STILL,
    TAKEN,
    measure,
    pick_losses,
    report,
    study_season,
)
from arena.engine.state import GameConfig
from arena.match import load_bot, run_match
from arena.tournament.store import MatchRecord, Rating, Store

BOTS_DIR = Path(__file__).parent.parent / "bots"
SMALL = GameConfig(width=12, height=12, max_turns=60)
# No energy, so nothing happens that a test didn't ask for.
QUIET = GameConfig(width=12, height=12, max_turns=4, initial_energy_pairs=0, energy_every=99)
GREEDY = load_bot(BOTS_DIR / "greedy_bot.py")
RANDOM = load_bot(BOTS_DIR / "random_bot.py")


def do_nothing(obs):
    return {}


def play(a, b, config=SMALL, seed=0):
    return run_match((a, b), seed=seed, config=config)


# --- counting -------------------------------------------------------------------------------


def test_each_unit_turn_is_counted_as_what_it_was():
    """Player 0 starts at (2,2), (3,2) and (2,3), with ids 0, 1 and 2."""
    script = [
        {"1": "E", "2": "N"},  # 1 paints an empty cell; 2 is blocked by unit 0
        {"1": "W"},  # back onto its own cell
        {},
        {"1": "N"},  # another empty cell
    ]

    def scripted(obs):
        return {"moves": script[obs["turn"]]}

    me, other = measure(play(scripted, do_nothing, QUIET).replay)
    assert me.uses == {NEW: 2, OWN: 1, BLOCKED: 1, STILL: 8}
    assert other.uses == {STILL: 12}
    assert me.cells == [3, 4, 4, 4, 5]
    assert me.units == [3] * 5
    assert me.failures == {OWN_THERE: 1}
    assert me.away == 0 and me.stuck == 0


@pytest.mark.parametrize("seed", range(4))
def test_the_counts_add_up_to_the_real_result(seed):
    outcome = play(GREEDY, RANDOM, seed=seed)
    sides = measure(outcome.replay)
    for p, side in enumerate(sides):
        enemy = sides[1 - p]
        assert side.cells[-1] == outcome.result.scores[p]
        assert side.units[-1] == 3 + side.built
        assert side.collected == 3 * side.built + side.unspent
        assert side.energy[-1] == side.collected and len(side.energy) == len(side.cells)
        assert side.failures.total() == side.uses[BLOCKED]
        # Every unit is counted once per turn, except on the turn it is built.
        assert side.uses.total() == sum(side.units[1:]) - side.built
        # Cells only change hands by being painted. Building paints home, which moves don't cover.
        by_moving = 3 + side.uses[NEW] + side.uses[TAKEN] - enemy.uses[TAKEN]
        assert abs(side.cells[-1] - by_moving) <= side.built + enemy.built


def walks(*moves):
    """Replays a list of moves, one dict of unit -> direction per turn."""

    def bot(obs):
        return {"moves": moves[obs["turn"]] if obs["turn"] < len(moves) else {}}

    return bot


def test_the_cause_of_every_failed_move_is_found():
    """Player 0's units 0, 1, 2 start at (2,2), (3,2), (2,3); on this board player 1's are at
    (9,9), (8,9), (9,8)."""
    me, _ = measure(play(walks({"1": "S", "2": "E"}), do_nothing, QUIET).replay)
    assert me.failures == {OWN_SAME: 2}  # both want (3,3)
    me, _ = measure(play(walks({"0": "E"}), do_nothing, QUIET).replay)
    assert me.failures == {OWN_THERE: 1}
    me, _ = measure(play(walks(*[{"0": "W"}] * 4), do_nothing, QUIET).replay)
    assert me.failures == {EDGE: 2}  # two steps to the edge, then it can't go on
    # A failed move makes the unit behind it fail as well.
    me, _ = measure(play(walks(*[{"0": "E", "1": "W"}]), do_nothing, QUIET).replay)
    assert me.failures == {OWN_THERE: 2}


def test_a_standoff_with_the_enemy_is_recognised():
    config = GameConfig(
        width=7, height=6, max_turns=12, initial_energy_pairs=0, energy_every=99, start_units=1
    )
    # Homes are (2,2) and (4,3). Player 1 moves up to (4,2): one free cell, (3,2), between them.
    first = walks({}, *[{"0": "E"}] * 11)
    second = walks({"1": "N"}, *[{"1": "W"}] * 8, {}, {}, {})
    me, other = measure(play(first, second, config).replay)
    assert me.failures[ENEMY_SAME] == other.failures[ENEMY_SAME] == 8
    assert (me.stuck, me.longest_stuck) == (other.stuck, other.longest_stuck) == (8, 8)
    # Then the enemy stops trying. Unit 0 gets the cell, and now the enemy itself is in the way.
    assert me.failures[ENEMY_THERE] == 2


def test_missed_builds_are_explained():
    def collects_but_never_builds(obs):
        return {"moves": GREEDY(obs)["moves"]}

    def never_leaves_home(obs):
        action = GREEDY(obs)
        at_home = next(u["id"] for u in obs["units"] if [u["x"], u["y"]] == [2, 2])
        return {"moves": {**action["moves"], str(at_home): "STAY"}, "build": True}

    # Energy that only arrived during a turn isn't a missed chance, so greedy never misses one.
    prompt, _ = measure(play(GREEDY, do_nothing).replay)
    assert prompt.built > 0 and prompt.not_built == 0

    lazy, _ = measure(play(collects_but_never_builds, do_nothing).replay)
    assert lazy.built == 0 and lazy.unspent >= 3 and lazy.not_built > 0

    stuck, _ = measure(play(never_leaves_home, do_nothing).replay)
    assert stuck.built == 0 and stuck.not_built == 0
    assert stuck.blocked_by_own > 0 and stuck.blocked_by_enemy == 0


def test_an_enemy_on_home_is_not_mistaken_for_the_bots_own_unit():
    """A real bot once "fixed" its own unit's position because the report was unclear."""
    replay = play(GREEDY, load_bot(BOTS_DIR / "blocker_bot.py"), GameConfig()).replay
    victim, _ = measure(replay)
    assert victim.blocked_by_enemy > 50 and victim.blocked_by_own == 0
    line = f"an opposing unit stood on home: {victim.blocked_by_enemy}, 0"
    assert line in report(replay, me=0)


# --- the report -----------------------------------------------------------------------------


def test_a_report_is_short_and_shows_both_players():
    text = report(play(RANDOM, GREEDY).replay, me=0)
    assert text.startswith("You lost ")
    assert "always had fewer cells" in text
    assert "\n60 | " in text and "\n100 | " not in text  # this game had 60 turns
    assert len(text) < 2600  # about 650 tokens


def test_both_players_get_the_same_facts_from_their_own_side():
    replay = play(RANDOM, GREEDY).replay
    a, b = replay["result"]["scores"]
    assert f"You lost {a}-{b}" in report(replay, me=0)
    winner = report(replay, me=1)
    assert f"You won {b}-{a}" in winner and "always had fewer" not in winner
    with pytest.raises(ValueError):
        report(replay, me=2)


def test_a_forfeit_is_explained_even_if_the_bot_was_ahead():
    def crashes(obs):
        if obs["turn"] >= 40:
            raise KeyError("lost")
        return GREEDY(obs)

    outcome = play(crashes, do_nothing)
    text = report(outcome.replay, 0, outcome.last_error[0])
    assert text.startswith("You lost ")
    assert "failed on 10 turns, so you forfeited" in text and "'lost'" in text
    assert "always had fewer cells" not in text


def test_a_match_that_ends_at_once_can_be_reported():
    replay = play(do_nothing, do_nothing, QUIET).replay
    replay["turns"] = []
    assert "You drew 3-3 after 0 turns." in report(replay, me=0)


# --- choosing losses ------------------------------------------------------------------------


def match(id, versions, scores, has_replay=True):
    winner = None if scores[0] == scores[1] else int(scores[1] > scores[0])
    return MatchRecord(
        id, 1, versions, 0, SMALL, 60, scores, winner, (), (0, 0), (None, None), has_replay
    )


def test_losses_come_from_the_opponents_that_win_most():
    matches = [
        match(1, (7, 1), (10, 90)),  # opponent 1 wins three times, once hugely
        match(2, (1, 7), (60, 50)),
        match(3, (7, 1), (30, 60)),
        match(4, (7, 2), (0, 100)),  # 2 and 3 win once; 2 by more
        match(5, (7, 3), (40, 50)),
        match(6, (7, 4), (90, 10)),  # a win, a draw and somebody else's match
        match(7, (7, 5), (50, 50)),
        match(8, (1, 2), (10, 20)),
        match(9, (7, 6), (0, 99), has_replay=False),
    ]
    assert [m.id for m in pick_losses(matches, 7)] == [3, 4, 5]
    assert [m.id for m in pick_losses(list(reversed(matches)), 7, count=1)] == [3]
    assert pick_losses(matches, 4)[0].id == 6
    assert pick_losses(matches, 99) == []


@pytest.fixture
def season(tmp_path):
    """A database with one season: "mine" loses to "secret_plan_bot" and beats nobody."""
    path = tmp_path / "arena.db"
    with Store(path) as store:
        mine = store.add_version("mine", "a", author="m")
        rival = store.add_version("secret_plan_bot", "b")
        store.record_match(1, (mine.id, rival.id), play(RANDOM, GREEDY))
        store.record_match(1, (rival.id, mine.id), play(GREEDY, RANDOM, seed=1))
        store.save_ratings(1, {v.id: Rating(25, 8, 2) for v in (mine, rival)})
        yield path, store, mine, rival


def test_reports_come_from_the_store_without_naming_the_opponent(season):
    _, store, mine, rival = season
    overview, (text,) = study_season(store, 1, mine.id)
    assert text.startswith("You lost ") and "secret" not in text + overview
    assert study_season(store, 1, rival.id).losses == []


def test_the_overview_compares_wins_with_losses(season):
    _, store, mine, rival = season
    overview = study_season(store, 1, mine.id).overview
    assert "won 0 of 2 matches. It lost at least once to 1 of 1 opponents" in overview
    assert "won 0 of 1 as player 0" in overview and "0 of 1 as player 1" in overview
    winner = study_season(store, 1, rival.id).overview
    assert "won 2 of 2 matches" in winner

    def row(text, name):
        return next(line for line in text.splitlines() if line.startswith(name)).split(" | ")[1:]

    wins, losses = row(overview, "painted cells at the end")
    assert wins == "-"  # no matches to average
    mean = [
        sum(m.scores[m.versions.index(v.id)] for m in store.matches(1)) / 2 for v in (mine, rival)
    ]
    assert losses == f"{mean[0]:.0f}, {mean[1]:.0f}"
    assert row(winner, "painted cells at the end") == [f"{mean[1]:.0f}, {mean[0]:.0f}", "-"]


def test_the_study_command(season, capsys):
    path, *_ = season
    assert cli.main(["study", "mine", "--db", str(path)]) == 0
    out = capsys.readouterr().out
    assert "You lost " in out and "Your bot won 0 of 2" in out
    assert cli.main(["study", "secret_plan_bot", "--db", str(path)]) == 0
    assert "no losses" in capsys.readouterr().out
    assert cli.main(["study", "mine", "--season", "5", "--db", str(path)]) == 2
