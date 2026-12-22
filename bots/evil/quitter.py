"""Kills its own process mid-match. Expected: immediate forfeit."""

import os


def act(obs):
    os._exit(0)
