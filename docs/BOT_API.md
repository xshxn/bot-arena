# Bot API (v1)

A bot is a Python file that defines one function:

```python
def act(obs: dict) -> dict: ...
```

It is called once per turn with an **observation** and returns an **action**.
Both are plain JSON-style dicts. (In Phase 2 the same dicts travel over stdin/stdout to a
sandboxed process, so a bot must not rely on anything else.)

## Observation (what your bot receives)

```json
{
  "player": 0,
  "turn": 12,
  "max_turns": 300,
  "width": 24,
  "height": 24,
  "build_cost": 3,
  "max_units": 12,
  "my_energy": 2,
  "enemy_energy": 4,
  "my_home": [2, 2],
  "enemy_home": [21, 21],
  "units": [{"id": 0, "owner": 0, "x": 5, "y": 2}, {"id": 3, "owner": 1, "x": 19, "y": 21}],
  "paint": [[-1, -1, 0, "... width values per row"], "... height rows"],
  "energy_cells": [[10, 4], [13, 19]]
}
```

- `paint[y][x]` is `-1` (unpainted), `0` or `1` (the player who painted it).
- `units` lists **all** units, yours and the enemy's. Yours have `"owner" == player`.

## Action (what your bot returns)

```json
{"moves": {"0": "N", "1": "E", "2": "STAY"}, "build": true}
```

- `moves`: unit id (as a string or int) → `"N"`, `"S"`, `"E"`, `"W"` or `"STAY"`.
  Units you leave out stay where they are.
- `build`: `true` to try to build a unit on your home cell this turn (see GAME_RULES.md).

## Being robust is the engine's job, not yours — but know the rules

- Anything malformed is ignored: unknown unit ids, enemy unit ids, bad directions, a reply
  that isn't a dict. Ignored moves mean `STAY`.
- `build` only counts if it is exactly `true`.
- If your bot raises an exception, all your units stay that turn and the error is counted.
- From Phase 2: each turn has a time limit, and bots have no network or disk access.

## Example

See `bots/random_bot.py`.
