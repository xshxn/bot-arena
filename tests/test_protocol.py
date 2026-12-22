import json

import pytest

from arena.engine.movement import PlayerAction
from arena.engine.protocol import action_to_json, observation, parse_action
from arena.engine.state import GameConfig, initial_state


def test_observation_is_plain_json():
    obs = observation(initial_state(GameConfig(), seed=3), player=1)
    assert json.loads(json.dumps(obs)) == obs
    assert obs["player"] == 1
    assert obs["my_home"] == [21, 21] and obs["enemy_home"] == [2, 2]
    assert len(obs["units"]) == 6


def test_parse_valid_action():
    a = parse_action({"moves": {"0": "N", "1": "E", 2: "W"}, "build": True})
    assert a == PlayerAction(moves={0: "N", 1: "E", 2: "W"}, build=True)


@pytest.mark.parametrize(
    "garbage",
    [None, 42, "N", [], {}, {"moves": "N"}, {"moves": None}, {"moves": [1, 2]}],
)
def test_garbage_means_do_nothing(garbage):
    assert parse_action(garbage) == PlayerAction()


def test_bad_entries_dropped_good_kept():
    raw = {"moves": {"0": "N", "x": "E", "1": "JUMP", "2": 5, "3": "STAY", True: "S"}}
    assert parse_action(raw).moves == {0: "N"}


@pytest.mark.parametrize("key", ["²", "٣", "9" * 5000, "--1", "", " 1"])
def test_hostile_unit_ids_are_dropped(key):
    assert parse_action({"moves": {key: "N"}}).moves == {}


def test_build_must_be_exactly_true():
    assert parse_action({"build": "yes"}).build is False
    assert parse_action({"build": 1}).build is False
    assert parse_action({"build": True}).build is True


def test_huge_reply_is_capped():
    raw = {"moves": {str(i): "N" for i in range(100_000)}}
    assert len(parse_action(raw).moves) <= 1000


def test_action_json_round_trip():
    a = PlayerAction(moves={3: "S", 1: "E"}, build=True)
    assert parse_action(json.loads(json.dumps(action_to_json(a)))) == a
