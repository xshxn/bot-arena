"""What we tell a model when we ask it for a bot.

The rules and the bot format come straight from docs/, so the prompt can't disagree with them.
The only example is the random bot: it shows the format without giving away a strategy. If the
model saw a strong bot, we couldn't tell its own ideas from a copy.
"""

from __future__ import annotations

from pathlib import Path

from arena.agents.llm import Message

ROOT = Path(__file__).parents[3]
RULES = ROOT / "docs" / "GAME_RULES.md"
BOT_API = ROOT / "docs" / "BOT_API.md"
EXAMPLE = ROOT / "bots" / "random_bot.py"

SYSTEM = """\
You are an expert programmer who writes bots for a strategy game. Your bots are judged only by \
the matches they win."""

TASK = """\
# Your task

Write the strongest bot you can. It will play many matches against many different bots, from \
both sides of the board. Only winning counts, not by how much.

- Think about how the game is won over all 300 turns, not only about the next move.
- The bot must never crash or run out of time. A simple bot that always works beats a clever \
one that fails.
- Use only the Python standard library, and put everything in one file.
- Given the same observations, it must make the same moves. If you want randomness, seed it from \
the observation, as the example does.
- The example only shows the format. It plays badly, so don't build on its strategy.

# Format of your reply

First one short paragraph describing your strategy. Then the complete bot in one single code \
block, like this:

My strategy is ...

```python
def act(obs: dict) -> dict:
    ...
```

Write no other code blocks. The code must be complete, because it is run exactly as you wrote it."""


def first_messages() -> list[Message]:
    """The start of a conversation that asks for a new bot."""
    # What never changes comes first: providers charge less for a beginning they've seen before.
    parts = [
        RULES.read_text(),
        BOT_API.read_text(),
        f"# Example bot\n\n```python\n{EXAMPLE.read_text()}```",
        TASK,
    ]
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": "\n\n".join(part.strip() for part in parts)},
    ]
