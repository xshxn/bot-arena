"""Mows the lawn: each unit gets its own band of rows and sweeps it left and right, over and
over. It never looks at the paint, so it's easy to predict."""


def act(obs: dict) -> dict:
    width, height = obs["width"], obs["height"]
    mine = [u for u in obs["units"] if u["owner"] == obs["player"]]
    moves = {}
    for i, unit in enumerate(mine):
        top = i * height // len(mine)
        rows = max(1, (i + 1) * height // len(mine) - top)
        x, y = unit["x"], unit["y"]
        if not top <= y < top + rows:
            moves[str(unit["id"])] = "S" if y < top else "N"
            continue
        # Even rows run east, odd rows run west; at the end of a row, go down one.
        eastward = (y - top) % 2 == 0
        at_end = x == (width - 1 if eastward else 0)
        if not at_end:
            moves[str(unit["id"])] = "E" if eastward else "W"
        else:
            moves[str(unit["id"])] = "S" if y < top + rows - 1 else "N"
    return {"moves": moves, "build": obs["my_energy"] >= obs["build_cost"]}
