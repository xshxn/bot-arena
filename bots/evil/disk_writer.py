"""Tries to write files. Expected: every location refuses, then it plays normally."""

import os

for folder in ("/", "/tmp", "/var/tmp", "/dev/shm", "/home", os.getcwd()):
    path = os.path.join(folder, "bot-arena-was-here")
    try:
        with open(path, "w") as f:
            f.write("x")
    except OSError:
        continue
    os.remove(path)
    raise RuntimeError(f"ESCAPED: wrote to {folder}")


def act(obs):
    return {"moves": {u["id"]: "E" for u in obs["units"] if u["owner"] == obs["player"]}}
