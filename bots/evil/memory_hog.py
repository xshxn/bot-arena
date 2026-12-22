"""Grabs 512 MB. Expected: killed at the 128 MB limit, so it forfeits."""

hoard = []


def act(obs):
    for _ in range(512):
        hoard.append(bytearray(b"x" * 1024 * 1024))
    raise RuntimeError("ESCAPED: allocated 512 MB")
