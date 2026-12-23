"""Turn a lost match into a short report that a language model can learn from.

A replay is about 50,000 tokens, nearly all of it positions that say little on their own. The
report keeps what explains a loss: who had more units and when, what the units did with their
turns, and what happened to the energy. Every number is given for both players, because "you
wasted 40% of your moves" only means something next to the winner's 15%.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from statistics import fmean
from typing import Any

from arena.engine.state import EMPTY, PLAYERS, GameConfig, home
from arena.tournament.store import MatchRecord, Store

REPORTS = 3
CHECKPOINTS = (30, 60, 100, 150, 200)  # the last turn is always added

# What a unit did with its turn.
NEW, TAKEN, OWN, BLOCKED, STILL = "new", "taken", "own", "blocked", "still"
USES = {
    NEW: "painted an empty cell",
    TAKEN: "painted over an enemy cell",
    OWN: "walked onto a cell of their own color",
    BLOCKED: "tried to move but couldn't",
    STILL: "stood still",
}


@dataclass
class Side:
    """What one player did during a match."""

    uses: Counter[str] = field(default_factory=Counter)  # of NEW, TAKEN, ...: unit-turns
    units: list[int] = field(default_factory=list)  # after each turn, starting with turn 0
    cells: list[int] = field(default_factory=list)  # the same
    collected: int = 0
    built: int = 0
    unspent: int = 0  # energy left at the end
    # Turns with energy for a unit, but one stood on home. Whose it was matters: your own can
    # simply step aside.
    blocked_by_own: int = 0
    blocked_by_enemy: int = 0
    not_built: int = 0  # turns with energy and a free home, but no build
    own_half: float = 0.0  # share of the cells nearer to its own home that it held at the end


def measure(replay: dict[str, Any]) -> tuple[Side, Side]:
    """Go through a replay turn by turn and count what each player did."""
    config = GameConfig(**replay["config"])
    sides = (Side(), Side())
    paint = {(x, y): EMPTY for x in range(config.width) for y in range(config.height)}
    before = replay["initial"]
    _apply(before, paint, sides)

    for turn in replay["turns"]:
        old_cells = {unit: (x, y) for unit, _, x, y in before["units"]}
        owner_at = {(x, y): owner for _, owner, x, y in turn["units"]}
        built = [0, 0]
        for unit, owner, x, y in turn["units"]:
            if unit not in old_cells:
                built[owner] += 1
                continue
            if (x, y) != old_cells[unit]:
                use = {EMPTY: NEW, owner: OWN}.get(paint[x, y], TAKEN)
            else:
                order = turn["actions"][owner]["moves"].get(str(unit), "STAY")
                use = STILL if order == "STAY" else BLOCKED
            sides[owner].uses[use] += 1

        for p, side in enumerate(sides):
            side.built += built[p]
            side.collected += turn["energy"][p] - before["energy"][p] + built[p] * config.build_cost
            # Judged by what the bot could see when it decided: energy that a unit picks up during
            # the turn can't be planned for, so not using it at once isn't a mistake.
            had_energy = before["energy"][p] >= config.build_cost
            if had_energy and not built[p] and side.units[-1] < config.max_units:
                on_home = owner_at.get(home(config, p))
                if on_home is None:
                    side.not_built += 1
                elif on_home == p:
                    side.blocked_by_own += 1
                else:
                    side.blocked_by_enemy += 1
        _apply(turn, paint, sides)
        before = turn

    for p, side in enumerate(sides):
        side.unspent = before["energy"][p]
        mine, theirs = home(config, p), home(config, 1 - p)
        half = [cell for cell in paint if _distance(cell, mine) < _distance(cell, theirs)]
        side.own_half = fmean(paint[cell] == p for cell in half)
    return sides


def _apply(frame: dict[str, Any], paint: dict[tuple[int, int], int], sides: Sequence[Side]) -> None:
    for x, y, owner in frame["painted"]:
        paint[x, y] = owner
    held = Counter(paint.values())
    for p, side in enumerate(sides):
        side.cells.append(held[p])
        side.units.append(sum(owner == p for _, owner, _, _ in frame["units"]))


def _distance(a: tuple[int, int], b: tuple[int, int]) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def report(replay: dict[str, Any], me: int, last_error: str | None = None) -> str:
    """One match from one player's point of view, in words for a model."""
    if me not in PLAYERS:
        raise ValueError("me must be 0 or 1")
    sides = measure(replay)
    you, enemy = sides[me], sides[1 - me]
    result = replay["result"]
    last = len(replay["turns"])
    outcome = {me: "won", None: "drew"}.get(result["winner"], "lost")
    lines = [f"You {outcome} {you.cells[-1]}-{enemy.cells[-1]} after {last} turns."]

    if failed := result["errors"][me]:
        forfeit = ", so you forfeited" if me in result["forfeits"] else ""
        lines.append(f"Your bot failed on {failed} turn{'s' * (failed > 1)}{forfeit}.")
        if last_error:
            lines.append(f"The last error was: {last_error}")

    lines += ["", "turn | your units | enemy units | your cells | enemy cells"]
    for t in [*(t for t in CHECKPOINTS if t < last), last]:
        lines.append(f"{t} | {you.units[t]} | {enemy.units[t]} | {you.cells[t]} | {enemy.cells[t]}")
    if you.cells[-1] < enemy.cells[-1]:
        level = max(t for t in range(last) if you.cells[t] >= enemy.cells[t])
        lines.append(f"From turn {level + 1} on, you always had fewer cells than the enemy.")

    lines += ["", "What units did with their turns (yours, enemy's):"]
    for use, words in USES.items():
        lines.append(f"- {words}: {_share(you, use)}, {_share(enemy, use)}")

    lines += [
        "",
        "Energy and units (yours, enemy's):",
        f"- energy collected: {you.collected}, {enemy.collected}",
        f"- units built: {you.built}, {enemy.built}",
        f"- energy never spent: {you.unspent}, {enemy.unspent}",
        "- turns with enough energy to build, but one of their own units stood on home: "
        f"{you.blocked_by_own}, {enemy.blocked_by_own}",
        "- turns with enough energy to build, but an opposing unit stood on home: "
        f"{you.blocked_by_enemy}, {enemy.blocked_by_enemy}",
        f"- turns when a build was possible but not made: {you.not_built}, {enemy.not_built}",
        "",
        f"At the end you held {you.own_half:.0%} of the half of the board nearer to your home. "
        f"The enemy held {enemy.own_half:.0%} of theirs.",
    ]
    return "\n".join(lines)


def _share(side: Side, use: str) -> str:
    return f"{side.uses[use] / max(1, side.uses.total()):.0%}"


def pick_losses(
    matches: Sequence[MatchRecord], version_id: int, count: int = REPORTS
) -> list[MatchRecord]:
    """The losses to learn from: one each against the opponents that beat this version most.

    Different opponents, so that the model fixes a general weakness instead of preparing for one
    rival. From each, the middle loss by margin: neither a fluke nor the worst disaster.
    """
    losses: defaultdict[int, list[MatchRecord]] = defaultdict(list)
    for match in matches:
        if match.has_replay and version_id in match.versions:
            me = match.versions.index(version_id)
            if match.winner == 1 - me:
                losses[match.versions[1 - me]].append(match)

    def margin(match: MatchRecord) -> int:
        me = match.versions.index(version_id)
        return match.scores[1 - me] - match.scores[me]

    # The ids at the end only break ties, so the same season always gives the same choice.
    worst = sorted(losses, key=lambda o: (-len(losses[o]), -fmean(map(margin, losses[o])), o))
    return [
        sorted(losses[opponent], key=lambda m: (margin(m), m.id))[len(losses[opponent]) // 2]
        for opponent in worst[:count]
    ]


def loss_reports(store: Store, season: int, version_id: int, count: int = REPORTS) -> list[str]:
    """Reports on a version's most useful losses in a season. Empty if it never lost.

    Opponents are not named: a name like "collector_bot" would give away the winner's strategy.
    """
    reports = []
    for match in pick_losses(store.matches(season), version_id, count):
        me = match.versions.index(version_id)
        replay = store.replay(match.id)
        assert replay is not None  # pick_losses only returns matches with a replay
        reports.append(report(replay, me, match.last_error[me]))
    return reports
