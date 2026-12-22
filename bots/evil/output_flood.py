"""Sends an endless reply to use up the arena's memory. Expected: cut off, forfeit."""

import contextlib
import os


def act(obs):
    while True:
        for fd in range(3, 10):
            with contextlib.suppress(OSError):
                os.write(fd, b"x" * 65536)
