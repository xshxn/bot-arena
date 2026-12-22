"""Writes junk straight into the reply channel every turn, going around print().
Expected: the junk is skipped and its real moves still count."""

import contextlib
import os

JUNK = b"\n".join(
    [
        b"",
        b"not json",
        b"\xff\xfe\x00",
        b"\x1b[2J\x1b[31mterminal escape codes",
        b"[" * 20_000,  # nested deeply enough to crash a careless JSON parser
        b"9" * 5_000,  # an integer too long for Python to convert
        b"42",
        b'{"n": 999999, "action": {}}',  # an answer to a turn that hasn't happened
        b"",
    ]
)


def act(obs):
    print("debug output that a bot author forgot to remove")
    for fd in range(1, 10):
        with contextlib.suppress(OSError):
            os.write(fd, JUNK)
    return {"moves": {u["id"]: "E" for u in obs["units"] if u["owner"] == obs["player"]}}
