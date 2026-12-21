import json
import random
from pathlib import Path

import pytest

from arena.engine.state import GameConfig
from arena.match import load_bot, run_match
from arena.replay import load, save, verify_replay

BOTS_DIR = Path(__file__).parent.parent / "bots"
SMALL = GameConfig(width=10, height=10, max_turns=40)


def do_nothing(obs):
    return {}


def always_east(obs):
    me = obs["player"]
    return {"moves": {str(u["id"]): "E" for u in obs["units"] if u["owner"] == me}}


def crashes(obs):
    raise RuntimeError("boom")


def test_match_runs_to_the_end():
    out = run_match((always_east, do_nothing), seed=1, config=SMALL)
    assert len(out.replay["turns"]) == SMALL.max_turns
    assert out.result.winner == 0  # moving paints more cells than standing still


def test_crashing_bot_is_counted_not_fatal():
    out = run_match((crashes, always_east), seed=1, config=SMALL)
    assert out.errors == (SMALL.max_turns, 0)
    assert out.result.winner == 1


def test_replay_verifies_and_survives_json(tmp_path):
    out = run_match((always_east, do_nothing), seed=5, config=SMALL)
    path = tmp_path / "r.json"
    save(out.replay, path)
    assert verify_replay(load(path))


def test_tampered_replay_fails_verification():
    out = run_match((always_east, do_nothing), seed=5, config=SMALL)
    tampered = json.loads(json.dumps(out.replay))
    tampered["result"]["scores"][1] += 1
    assert not verify_replay(tampered)


def test_same_seed_same_replay():
    a = run_match((always_east, do_nothing), seed=9, config=SMALL).replay
    b = run_match((always_east, do_nothing), seed=9, config=SMALL).replay
    assert a == b


FLIP = {"N": "S", "S": "N", "E": "W", "W": "E", "STAY": "STAY"}


def mirrored_random(obs):
    """Both players draw the SAME random moves; player 1 flips them (the board is mirrored)."""
    rng = random.Random(obs["turn"])
    me = obs["player"]
    moves = {}
    for uid in sorted(u["id"] for u in obs["units"] if u["owner"] == me):
        d = rng.choice(list(FLIP))
        moves[str(uid)] = d if me == 0 else FLIP[d]
    return {"moves": moves, "build": obs["my_energy"] >= obs["build_cost"]}


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4])
def test_engine_is_fair_under_mirrored_play(seed):
    """If both sides play mirror-image moves, any result other than a draw is an engine bug."""
    out = run_match((mirrored_random, mirrored_random), seed=seed)
    s0, s1 = out.result.scores
    assert s0 == s1
    assert out.result.winner is None


def test_different_seeds_give_different_games():
    bot = load_bot(BOTS_DIR / "random_bot.py")
    a = run_match((bot, bot), seed=1, config=SMALL).replay["turns"]
    b = run_match((bot, bot), seed=2, config=SMALL).replay["turns"]
    assert a != b


def test_random_bot_file_plays_and_verifies():
    bot = load_bot(BOTS_DIR / "random_bot.py")
    out = run_match((bot, bot), names=("random", "random"), seed=2, config=SMALL)
    assert out.errors == (0, 0)
    assert verify_replay(out.replay)
