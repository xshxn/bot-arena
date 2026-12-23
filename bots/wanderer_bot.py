"""Walks in straight lines and turns at random when it reaches an edge or another unit. Uses
memory between turns: each unit remembers which way it was going."""

import random

STEPS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}
heading = {}  # unit id -> direction; starts empty in every match


def act(obs: dict) -> dict:
    # Seeded from what it sees, so the same match always plays out the same way.
    rng = random.Random(f"{obs['turn']}|{obs['player']}|{obs['energy_cells']}")
    taken = {(u["x"], u["y"]) for u in obs["units"]}
    moves = {}
    for unit in obs["units"]:
        if unit["owner"] != obs["player"]:
            continue
        options = []
        for name, (dx, dy) in STEPS.items():
            x, y = unit["x"] + dx, unit["y"] + dy
            if 0 <= x < obs["width"] and 0 <= y < obs["height"] and (x, y) not in taken:
                options.append(name)
        if not options:
            continue
        if heading.get(unit["id"]) not in options:
            heading[unit["id"]] = rng.choice(options)
        direction = heading[unit["id"]]
        moves[str(unit["id"])] = direction
        taken.add((unit["x"] + STEPS[direction][0], unit["y"] + STEPS[direction][1]))
    return {"moves": moves, "build": obs["my_energy"] >= obs["build_cost"]}
