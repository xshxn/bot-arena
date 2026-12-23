"""Splits the board between its units: each one only works on the cells it is closest to, so
they never crowd together."""

from collections import deque

STEPS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}


def act(obs: dict) -> dict:
    me = obs["player"]
    width, height = obs["width"], obs["height"]
    mine = [u for u in obs["units"] if u["owner"] == me]
    blocked = {(u["x"], u["y"]) for u in obs["units"]}  # plus cells my units step into
    energy = {tuple(cell) for cell in obs["energy_cells"]}
    cells = [(x, y) for y in range(height) for x in range(width)]
    enemy = {(x, y) for x, y in cells if obs["paint"][y][x] == 1 - me}
    blank = {(x, y) for x, y in cells if obs["paint"][y][x] == -1}
    useful = energy | enemy | blank
    areas = {unit["id"]: set() for unit in mine}
    for x, y in useful:
        closest = min(mine, key=lambda u: (abs(u["x"] - x) + abs(u["y"] - y), u["id"]))
        areas[closest["id"]].add((x, y))

    moves = {}
    for unit in mine:
        for goals in (areas[unit["id"]], energy | enemy | blank):
            found = walk(unit, goals, blocked, width, height)
            if found:
                direction, next_cell, goal = found
                moves[str(unit["id"])] = direction
                blocked.add(next_cell)
                for group in (energy, enemy, blank):
                    group.discard(goal)  # so my other units pick something else
                break
    return {"moves": moves, "build": obs["my_energy"] >= obs["build_cost"]}


def walk(unit, goals, blocked, width, height):
    """Breadth-first search. Returns (direction, next cell, goal) for the nearest goal, or None.
    Only the first step has to be free: units further away will have moved by then."""
    start = (unit["x"], unit["y"])
    seen = {start}
    queue = deque([(start, None, None)])
    while queue:
        cell, first, first_cell = queue.popleft()
        if first and cell in goals:
            return first, first_cell, cell
        for name, (dx, dy) in STEPS.items():
            nxt = (cell[0] + dx, cell[1] + dy)
            if nxt in seen or not (0 <= nxt[0] < width and 0 <= nxt[1] < height):
                continue
            if first is None and nxt in blocked:
                continue
            seen.add(nxt)
            queue.append((nxt, first or name, first_cell or nxt))
    return None
