"""Runs INSIDE the container: loads the bot's code and answers one JSON line per turn.

This file is never imported by the arena. sandbox.py reads its text and passes it to
`python -c` in the container, so it may only use the standard library.

Nothing here is a security boundary: the bot shares this process and can tamper with it.
Safety comes from the container's limits and from sandbox.py distrusting every reply.

Conversation (one JSON object per line):
    harness -> arena   {"booted": true}
    arena -> harness   {"source": "<the bot's Python code>"}
    harness -> arena   {"loaded": true}                       or {"error": "..."}
    arena -> harness   {"n": 1, "obs": {...}}
    harness -> arena   {"n": 1, "action": {...}}              or {"n": 1, "error": "..."}
"""

import json
import os
import sys
import traceback
import types


def describe(error):
    """'ValueError: boom (bot.py line 12)' - short, but enough to fix the bug."""
    lines = [f.lineno for f in traceback.extract_tb(error.__traceback__) if f.filename == "bot.py"]
    if isinstance(error, SyntaxError):
        lines = [error.lineno]
    where = f" (bot.py line {lines[-1]})" if lines else ""
    return f"{type(error).__name__}: {error}{where}"[:300]


def main():
    # Keep private copies of stdin/stdout, then point the standard ones at /dev/null, so a
    # bot that calls print() or input() can't corrupt the conversation by accident.
    requests = os.fdopen(os.dup(0), "rb")
    replies = os.fdopen(os.dup(1), "wb")
    devnull = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(devnull, fd)

    def send(message):
        replies.write(json.dumps(message).encode() + b"\n")
        replies.flush()

    send({"booted": True})
    source = json.loads(requests.readline())["source"]
    module = types.ModuleType("bot")
    sys.modules["bot"] = module
    try:
        exec(compile(source, "bot.py", "exec"), module.__dict__)
        act = module.act
    except BaseException as error:  # including SystemExit
        send({"error": describe(error)})
        return
    send({"loaded": True})

    for line in requests:
        request = json.loads(line)
        try:
            send({"n": request["n"], "action": act(request["obs"])})
        except BaseException as error:
            send({"n": request["n"], "error": describe(error)})


main()
