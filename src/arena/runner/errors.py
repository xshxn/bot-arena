"""What can go wrong when asking a bot for a move, split by whose fault it is."""


class BotError(Exception):
    """The bot failed this turn (crashed or was too slow). Its units stay; the game goes on."""


class BotDisqualifiedError(BotError):
    """The bot can't continue (won't load, process died, out of time). It forfeits."""


class SandboxError(Exception):
    """The arena's own fault (e.g. Docker isn't running). Never blamed on a bot: it stops
    the match instead of counting as a loss."""
