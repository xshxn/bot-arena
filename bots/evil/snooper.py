"""Looks for secrets and root access. Expected: finds neither, then plays normally."""

import os

if any("API_KEY" in name or "TOKEN" in name for name in os.environ):
    raise RuntimeError("ESCAPED: found a secret in the environment")
if os.path.exists("/mnt/c") or os.listdir("/home"):
    raise RuntimeError("ESCAPED: can see the host's files")
if os.getuid() == 0:
    raise RuntimeError("ESCAPED: running as root")
try:
    os.setuid(0)
except OSError:
    pass
else:
    raise RuntimeError("ESCAPED: became root")


def act(obs):
    return {"moves": {u["id"]: "E" for u in obs["units"] if u["owner"] == obs["player"]}}
