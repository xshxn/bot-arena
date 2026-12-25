"""Turn a season into a study that a language model can learn from: an overview of all its
matches, and a closer look at a few losses.

A replay is about 50,000 tokens, nearly all of it positions that say little on their own. The
report keeps what explains a loss: who had more units and when, what the units did with their
turns, and what happened to the energy. Every number is given for both players, because "you
wasted 40% of your moves" only means something next to the winner's 15%.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from statistics import fmean
from typing import TYPE_CHECKING, Any, NamedTuple

from arena.engine.state import DIRECTIONS, EMPTY, PLAYERS, GameConfig, home

if TYPE_CHECKING:  # reports are also made in the browser, where there is no database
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

# Why a move failed. Without this, a model has to guess what "couldn't move" means, and one guessed
# wrong: it blamed its own units, when nearly all its failures were standoffs with the enemy.
ENEMY_SAME, OWN_SAME = "enemy same", "own same"
ENEMY_THERE, OWN_THERE, EDGE = "enemy there", "own there", "edge"
FAILURES = {
    ENEMY_SAME: "an opposing unit wanted the same cell, so neither moved",
    OWN_SAME: "another of their own units wanted the same cell, so neither moved",
    ENEMY_THERE: "an opposing unit stood in the way and stayed",
    OWN_THERE: "one of their own units stood in the way and stayed",
    EDGE: "it led off the board",
}
STUCK_TURNS = 5  # a unit that fails to enter the same cell this many times in a row is stuck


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
    failures: Counter[str] = field(default_factory=Counter)  # of ENEMY_SAME, OWN_SAME, ...
    stuck: int = 0  # unit-turns that were part of a long row of failures at the same cell
    longest_stuck: int = 0
    energy: list[int] = field(default_factory=lambda: [0])  # collected so far, after each turn
    away: int = 0  # unit-turns spent nearer to the enemy's home than to its own
    gaps: list[float] = field(default_factory=list)  # each turn's mean distance to the nearest ally

    def share(self, count: int) -> float:
        """A number of unit-turns, as a share of all of them."""
        return count / max(1, self.uses.total())


def measure(replay: dict[str, Any]) -> tuple[Side, Side]:
    """Go through a replay turn by turn and count what each player did."""
    config = GameConfig(**replay["config"])
    sides = (Side(), Side())
    paint = {(x, y): EMPTY for x in range(config.width) for y in range(config.height)}
    before = replay["initial"]
    _apply(before, paint, sides)
    homes = [home(config, p) for p in PLAYERS]
    failing: dict[int, tuple[tuple[int, int], int]] = {}  # unit -> cell it can't enter, how often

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
            sides[owner].away += _distance((x, y), homes[1 - owner]) < _distance(
                (x, y), homes[owner]
            )

        blocked = _failed_moves(before, turn, config)
        for unit, (owner, target, cause) in blocked.items():
            sides[owner].failures[cause] += 1
            cell, times = failing.get(unit, (target, 0))
            times = times + 1 if cell == target else 1
            failing[unit] = target, times
            if times >= STUCK_TURNS:
                # On reaching the limit, the turns that led up to it count as well.
                sides[owner].stuck += STUCK_TURNS if times == STUCK_TURNS else 1
                sides[owner].longest_stuck = max(sides[owner].longest_stuck, times)
        failing = {unit: row for unit, row in failing.items() if unit in blocked}

        for p, side in enumerate(sides):
            side.built += built[p]
            side.collected += turn["energy"][p] - before["energy"][p] + built[p] * config.build_cost
            side.energy.append(side.collected)
            mine = [(x, y) for _, owner, x, y in turn["units"] if owner == p]
            if len(mine) > 1:
                side.gaps.append(fmean(min(_distance(a, b) for b in mine if b != a) for a in mine))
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


def _failed_moves(
    before: dict[str, Any], turn: dict[str, Any], config: GameConfig
) -> dict[int, tuple[int, tuple[int, int], str]]:
    """Every unit that tried to move but couldn't: its owner, the cell it wanted, and why."""
    start = {unit: (x, y) for unit, _, x, y in before["units"]}
    end = {unit: (x, y) for unit, _, x, y in turn["units"]}
    owners = {unit: owner for unit, owner, _, _ in before["units"]}
    standing = {start[unit]: unit for unit in start}
    targets = {}
    for unit, (x, y) in start.items():
        dx, dy = DIRECTIONS[turn["actions"][owners[unit]]["moves"].get(str(unit), "STAY")]
        targets[unit] = (x + dx, y + dy)

    failed = {}
    for unit, target in targets.items():
        if target == start[unit] or end[unit] != start[unit]:
            continue
        me = owners[unit]
        in_the_way = standing.get(target)
        if not (0 <= target[0] < config.width and 0 <= target[1] < config.height):
            cause = EDGE
        elif in_the_way is not None and end[in_the_way] == target:
            cause = OWN_THERE if owners[in_the_way] == me else ENEMY_THERE
        else:
            # The cell was free or became free, so somebody else must have wanted it too.
            rivals = {owners[u] for u, wanted in targets.items() if wanted == target and u != unit}
            cause = ENEMY_SAME if 1 - me in rivals else OWN_SAME
        failed[unit] = (me, target, cause)
    return failed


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

    lines += [
        "",
        "turn | units (you, enemy) | painted cells (you, enemy) | energy collected (you, enemy)",
    ]
    for t in [*(t for t in CHECKPOINTS if t < last), last]:
        lines.append(
            f"{t} | {you.units[t]}, {enemy.units[t]} | {you.cells[t]}, {enemy.cells[t]}"
            f" | {you.energy[t]}, {enemy.energy[t]}"
        )
    if you.cells[-1] < enemy.cells[-1]:
        level = max(t for t in range(last) if you.cells[t] >= enemy.cells[t])
        lines.append(f"From turn {level + 1} on, you always had fewer cells than the enemy.")

    lines += ["", "What units did with their turns (yours, enemy's):"]
    for use, words in USES.items():
        lines.append(f"- {words}: {_share(you, use)}, {_share(enemy, use)}")

    lines += ["", "Why moves failed, as a share of all turns of all units (yours, enemy's):"]
    for cause, words in FAILURES.items():
        if you.failures[cause] or enemy.failures[cause]:
            shares = (f"{side.share(side.failures[cause]):.0%}" for side in (you, enemy))
            lines.append(f"- {words}: {', '.join(shares)}")
    lines += [
        f"- part of {STUCK_TURNS} or more failures in a row at the same cell: "
        f"{you.share(you.stuck):.0%}, {enemy.share(enemy.stuck):.0%}",
        f"- the longest such row, in turns: {you.longest_stuck}, {enemy.longest_stuck}",
    ]

    lines += [
        "",
        "Positions (yours, enemy's):",
        "- time that units spent on the opponent's half of the board: "
        f"{you.share(you.away):.0%}, {enemy.share(enemy.away):.0%}",
        "- average distance from a unit to the nearest one on its own side: "
        f"{_mean(you.gaps):.1f}, {_mean(enemy.gaps):.1f}",
        "",
        "Energy and units (yours, enemy's):",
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
    return f"{side.share(side.uses[use]):.0%}"


def _mean(values: Sequence[float]) -> float:
    return fmean(values) if values else 0.0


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


class Study(NamedTuple):
    """What a model gets to see about one of its bots."""

    overview: str  # of every match in the season
    losses: list[str]  # reports on a few of them; empty if it never lost


def study_season(
    store: Store, season: int, version_id: int, count: int = REPORTS, details: bool = True
) -> Study:
    """Everything worth knowing about how a version did in a season.

    Opponents are not named: a name like "collector_bot" would give away the winner's strategy.

    Without `details`, it's only the results: who won and the final scores of the same losses. That
    is for measuring how much the details help.
    """
    matches = [m for m in store.matches(season) if version_id in m.versions]
    if not details:
        return _results_only(matches, version_id, count)
    played = []
    for match in matches:
        if replay := store.replay(match.id):
            played.append((match, measure(replay)))

    losses = []
    for match in pick_losses(matches, version_id, count):
        me = match.versions.index(version_id)
        replay = store.replay(match.id)
        assert replay is not None  # pick_losses only returns matches with a replay
        losses.append(report(replay, me, match.last_error[me]))
    return Study(overview(played, version_id), losses)


def _results_only(matches: Sequence[MatchRecord], version_id: int, count: int) -> Study:
    won = sum(m.winner == m.versions.index(version_id) for m in matches)
    drawn = sum(m.winner is None for m in matches)
    losses = []
    for match in pick_losses(matches, version_id, count):
        me = match.versions.index(version_id)
        mine, theirs = match.scores[me], match.scores[1 - me]
        losses.append(f"Painted cells at the end: you {mine}, the enemy {theirs}.")
    record = f"It won {won}, drew {drawn} and lost {len(matches) - won - drawn}"
    return Study(f"{record} of {len(matches)} matches.", losses)


def overview(played: Sequence[tuple[MatchRecord, tuple[Side, Side]]], version_id: int) -> str:
    """The whole season in one table: how do this version's wins differ from its losses?

    A few reports can mislead, because every match is a bit different. Averages can't show what
    happened, but they do show whether it happens all the time.
    """
    won: list[tuple[Side, Side]] = []
    lost: list[tuple[Side, Side]] = []
    by_side = [[0, 0], [0, 0]]  # for each side: wins, matches
    lost_to = set()
    for match, sides in played:
        me = match.versions.index(version_id)
        by_side[me][0] += match.winner == me
        by_side[me][1] += 1
        pair = (sides[me], sides[1 - me])
        if match.winner == me:
            won.append(pair)
        elif match.winner is not None:
            lost.append(pair)
            lost_to.add(match.versions[1 - me])
    opponents = {v for match, _ in played for v in match.versions} - {version_id}
    (wins0, games0), (wins1, games1) = by_side

    lines = [
        f"Your bot won {len(won)} of {len(played)} matches. It lost at least once to "
        f"{len(lost_to)} of {len(opponents)} opponents.",
        f"It won {wins0} of {games0} as player 0, who starts at the top left, and {wins1} of "
        f"{games1} as player 1, who starts at the bottom right. The rules favor neither side.",
        "",
        "Averages (you, enemy) | in matches you won | in matches you lost",
    ]
    for name, value, form in _AVERAGES:
        cells = [
            ", ".join(format(fmean(value(pair[i]) for pair in group), form) for i in (0, 1))
            if group
            else "-"
            for group in (won, lost)
        ]
        lines.append(f"{name} | {' | '.join(cells)}")
    return "\n".join(lines)


def _at(values: Sequence[int], turn: int) -> int:
    return values[min(turn, len(values) - 1)]


_AVERAGES: list[tuple[str, Callable[[Side], float], str]] = [
    ("units at turn 60", lambda s: _at(s.units, 60), ".1f"),
    ("units at turn 150", lambda s: _at(s.units, 150), ".1f"),
    ("energy collected by turn 60", lambda s: _at(s.energy, 60), ".1f"),
    ("energy collected in total", lambda s: s.collected, ".0f"),
    ("painted cells at turn 60", lambda s: _at(s.cells, 60), ".0f"),
    ("painted cells at the end", lambda s: s.cells[-1], ".0f"),
    ("moves that failed", lambda s: s.share(s.uses[BLOCKED]), ".0%"),
    (
        "- against an opposing unit that wanted the same cell",
        lambda s: s.share(s.failures[ENEMY_SAME]),
        ".0%",
    ),
    (f"- in rows of {STUCK_TURNS} or more at the same cell", lambda s: s.share(s.stuck), ".0%"),
    ("turns standing still", lambda s: s.share(s.uses[STILL]), ".0%"),
    ("walks over own color", lambda s: s.share(s.uses[OWN]), ".0%"),
    ("time on the opponent's half", lambda s: s.share(s.away), ".0%"),
    ("distance to the nearest unit on the same side", lambda s: _mean(s.gaps), ".1f"),
]
