"""Baseline bot #2: greedy.

Each turn, for each of my units (in id order):
1. Look at the 4 neighbouring cells and pick the most valuable free one:
   energy (4) > enemy paint (3) > unpainted (2). Cells I already own are worth nothing.
2. If no neighbour is worth anything, walk towards the nearest valuable cell (breadth-first
   search), skipping cells another of my units is already heading for, so units spread out.
3. Never step into a cell holding a unit or one another of my units already claimed this turn
   (that would just bounce).
Build whenever there's enough energy.

It's deliberately simple: no look-ahead, no reaction to the enemy. Its job is to be a
baseline that LLM-written bots must beat.
"""

from collections import deque

STEPS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}
ENERGY, ENEMY, BLANK = 4, 3, 2


def act(obs: dict) -> dict:
    me = obs["player"]
    width, height = obs["width"], obs["height"]
    paint = obs["paint"]
    energy = {tuple(c) for c in obs["energy_cells"]}
    occupied = {(u["x"], u["y"]) for u in obs["units"]}

    def value(x: int, y: int) -> int:
        if (x, y) in energy:
            return ENERGY
        p = paint[y][x]
        if p == -1:
            return BLANK
        return ENEMY if p != me else 0

    def inside(x: int, y: int) -> bool:
        return 0 <= x < width and 0 <= y < height

    claimed_next: set[tuple[int, int]] = set()  # cells my units will step into this turn
    claimed_goal: set[tuple[int, int]] = set()  # far-away goals already taken by a unit
    moves: dict[str, str] = {}

    my_units = sorted((u for u in obs["units"] if u["owner"] == me), key=lambda u: u["id"])
    for u in my_units:
        x, y = u["x"], u["y"]

        def free(nx: int, ny: int) -> bool:
            return inside(nx, ny) and (nx, ny) not in occupied and (nx, ny) not in claimed_next

        # 1. Best neighbour.
        best, best_value = None, 0
        for name, (dx, dy) in STEPS.items():
            nx, ny = x + dx, y + dy
            if free(nx, ny) and value(nx, ny) > best_value:
                best, best_value = name, value(nx, ny)

        # 2. Otherwise head for the nearest valuable cell.
        if best is None:
            best = _first_step_towards_value(x, y, inside, value, occupied, claimed_goal)
            if best is not None:
                dx, dy = STEPS[best]
                if not free(x + dx, y + dy):
                    best = None

        if best is not None:
            dx, dy = STEPS[best]
            claimed_next.add((x + dx, y + dy))
            moves[str(u["id"])] = best

    return {"moves": moves, "build": obs["my_energy"] >= obs["build_cost"]}


def _first_step_towards_value(x, y, inside, value, occupied, claimed_goal):
    """BFS from (x, y). Return the first move on a shortest path to the nearest unclaimed
    valuable cell, and claim that cell. Returns None if there is nothing worth going for."""
    seen = {(x, y)}
    queue = deque()
    for name, (dx, dy) in STEPS.items():
        nx, ny = x + dx, y + dy
        if inside(nx, ny) and (nx, ny) not in occupied:
            seen.add((nx, ny))
            queue.append((nx, ny, name))
    while queue:
        cx, cy, first = queue.popleft()
        if value(cx, cy) > 0 and (cx, cy) not in claimed_goal:
            claimed_goal.add((cx, cy))
            return first
        for dx, dy in STEPS.values():
            nx, ny = cx + dx, cy + dy
            if inside(nx, ny) and (nx, ny) not in seen:
                seen.add((nx, ny))
                queue.append((nx, ny, first))
    return None
