"""Starts 200 processes. Expected: stopped by the process limit, then plays normally.

Has a fuse: each child only sleeps for a few seconds, and there are never more than 200.
"""

import os
import time

started = 0
try:
    while started < 200:
        if os.fork() == 0:
            time.sleep(5)
            os._exit(0)
        started += 1
except OSError:
    pass  # the process limit stopped us
if started == 200:
    raise RuntimeError("ESCAPED: started 200 processes")


def act(obs):
    return {"moves": {u["id"]: "E" for u in obs["units"] if u["owner"] == obs["player"]}}
