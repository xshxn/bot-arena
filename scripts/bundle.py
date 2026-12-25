"""Pack what the website needs to play matches and to have bots written.

    uv run python scripts/bundle.py

    web/public/arena/python.json     the engine, for Python in the browser
    web/public/arena/bots.json       the bots a visitor can play against, with their code
    server/src/prompt.json           what the server tells a model, from the same text as the arena

Run it after changing the engine, the rules, a bot or the prompt. A test fails if you forget.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from arena.agents.prompt import visitor_prompt

ROOT = Path(__file__).parents[1]
DATA = ROOT / "web" / "public" / "data"
# match.py imports the sandbox, which is never started in a browser.
MODULES = (
    "agents/checks.py",
    "agents/study.py",
    "browser.py",
    "engine/movement.py",
    "engine/protocol.py",
    "engine/rules.py",
    "engine/state.py",
    "match.py",
    "replay.py",
    "runner/errors.py",
    "runner/harness.py",
    "runner/sandbox.py",
)
PACKAGES = ("", "agents/", "engine/", "runner/")

# Where the first line of a bot's own description doesn't say how it plays.
ABOUT = {
    "greedy_bot": "Every unit takes the most valuable cell next to it, without planning ahead.",
    "random_bot": "Every unit moves at random. The first opponent every new bot has to beat.",
}


def modules() -> dict[str, str]:
    source = ROOT / "src" / "arena"
    names = [f"{package}__init__.py" for package in PACKAGES] + list(MODULES)
    return {f"arena/{name}": (source / name).read_text(encoding="utf-8") for name in names}


def opponents() -> list[dict[str, Any]]:
    """The bots written by hand, then the newest version of every bot that evolved."""
    table = json.loads((DATA / "leaderboard.json").read_text(encoding="utf-8"))
    by_hand = [
        {
            "bot": row["bot"],
            "version": row["version"],
            "author": "human",
            "about": ABOUT.get(row["bot"], row["about"]),
            "code": (ROOT / "bots" / f"{row['bot']}.py").read_text(encoding="utf-8"),
        }
        for row in table
        if row["author"] == "human"
    ]
    evolved = []
    for bot in json.loads((DATA / "bots.json").read_text(encoding="utf-8")):
        code = json.loads((DATA / "code" / f"{bot['bot']}.json").read_text(encoding="utf-8"))
        evolved.append(
            {
                "bot": bot["bot"],
                "version": bot["current"],
                "author": bot["author"],
                "about": "",
                "code": code[str(bot["current"])],
            }
        )
    return by_hand + evolved


def bundle() -> dict[Path, str]:
    """Every file and what should be in it."""
    files = {
        "web/public/arena/python.json": modules(),
        "web/public/arena/bots.json": opponents(),
        "server/src/prompt.json": visitor_prompt(),
    }
    return {ROOT / name: json.dumps(value, indent=1) + "\n" for name, value in files.items()}


if __name__ == "__main__":
    for path, text in bundle().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"{path.relative_to(ROOT)}: {len(text) / 1000:.0f} KB")
