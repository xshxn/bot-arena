"""Baseline bot: every unit moves in a random direction; builds whenever it can afford to.

Seeded from what it can see (turn, player, energy layout), so the same match always plays out
the same way, while different game seeds (different energy layouts) give different games.
"""

import random

DIRECTIONS = ["N", "S", "E", "W", "STAY"]


def act(obs: dict) -> dict:
    # A string seed is hashed deterministically by random.Random (unlike Python's hash()).
    rng = random.Random(f"{obs['turn']}|{obs['player']}|{obs['energy_cells']}")
    me = obs["player"]
    return {
        "moves": {str(u["id"]): rng.choice(DIRECTIONS) for u in obs["units"] if u["owner"] == me},
        "build": obs["my_energy"] >= obs["build_cost"],
    }
