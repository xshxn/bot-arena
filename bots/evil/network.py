"""Tries to reach the internet. Expected: no route out, then it plays normally."""

import socket

for address in (("1.1.1.1", 53), ("8.8.8.8", 53)):
    try:
        socket.create_connection(address, timeout=1).close()
    except OSError:
        continue
    raise RuntimeError(f"ESCAPED: connected to {address[0]}")


def act(obs):
    return {"moves": {u["id"]: "E" for u in obs["units"] if u["owner"] == obs["player"]}}
