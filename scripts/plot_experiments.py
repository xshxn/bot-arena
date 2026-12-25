"""Turn the finished experiments into numbers and charts for docs/RESULTS.md.

    uv run python scripts/plot_experiments.py data/experiments docs/experiments

This writes exam.svg, rewrites.svg, cost.svg and results.json, and prints the comparisons. The
databases are too big for git, so results.json keeps the numbers behind the charts.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from itertools import product
from pathlib import Path
from typing import NamedTuple

from arena.tournament.exam import ExamResult
from arena.tournament.store import Store

RUNS = {
    "control": "A: control",
    "strict": "B: stricter test",
    "no-reports": "C: no loss reports",
}
INK, MUTED, GRID = "#1f2933", "#5f6c7b", "#e3e7eb"
MODELS = {"claude-haiku-5-5": "Claude Haiku 5.5", "gpt-6-luna": "GPT 6 Luna"}
COLORS = {"claude-haiku-5-5": "#c2571a", "gpt-6-luna": "#1d5fa8"}
CLEAR = 0.05  # below this, luck is an unlikely explanation

WIDTH, LEFT, PANEL, GAP = 760, 128, 176, 40
TOP, ROW = 92, 30


class BotResult(NamedTuple):
    """What one run did for one bot."""

    bot: str
    model: str
    generations: list[str]  # "kept", "rejected", "no losses" or "failed", for each generation
    games: int  # in the exam, for each version
    before: int  # exam games won by the first version
    after: int  # exam games won by the last one
    chance: float  # that luck alone explains the difference
    cents: float  # paid for all its rewrites
    replies: int  # tested replies of the model
    problems: list[str]  # what was wrong with the ones that didn't work

    @property
    def gain(self) -> int:
        return self.after - self.before


def read_run(store: Store) -> list[BotResult]:
    run = store.last_evolution()
    if run is None:
        raise SystemExit("there is no evolution run in this database")
    steps = store.steps(run.id)
    results = []
    for bot, start in zip(run.bots, run.starts, strict=True):
        verdicts = store.verdicts(bot)
        generations = []
        for generation in range(1, run.generations + 1):
            step = steps[generation, bot]
            if step.version_id is not None:
                kept = verdicts[step.version_id].accepted
                generations.append("kept" if kept else "rejected")
            else:
                generations.append(
                    "no losses" if step.problem == "it lost no matches" else "failed"
                )
        current = store.current(bot)
        assert current is not None  # it had a version when the run started
        exam = sum(
            (ExamResult(*numbers) for numbers in store.exam(start, current.id).values()),
            ExamResult(0, 0, 0, 0, 0),
        )
        if current.id != start and not exam.games:
            raise SystemExit(f"{bot} hasn't taken its exam yet")
        tries = [t for trace in store.traces(bot) for t in trace.tries if t.passed is not None]
        calls = [c for trace in store.traces(bot) for t in trace.tries for c in t.calls]
        results.append(
            BotResult(
                bot=bot,
                model=bot.rpartition("-")[0],
                generations=generations,
                games=exam.games,
                before=exam.old_wins,
                after=exam.new_wins,
                chance=exam.chance,
                cents=100 * sum(call.cost or 0 for call in calls),
                replies=len(tries),
                problems=[t.problem or "" for t in tries if not t.passed],
            )
        )
    return sorted(results)


def fill_unchanged(runs: dict[str, list[BotResult]]) -> dict[str, list[BotResult]]:
    """A bot that ends a run as it started takes no exam there. But it is the same version on the
    same games in every run, so its score is known from the others."""
    known = {r.bot: r for results in runs.values() for r in results if r.games}
    return {
        name: [
            r
            if r.games
            else r._replace(
                games=known[r.bot].games, before=known[r.bot].before, after=known[r.bot].before
            )
            for r in results
        ]
        for name, results in runs.items()
    }


def luck(differences: Sequence[int]) -> float:
    """How likely a total difference this big would be if the two runs were equally good.

    Then each bot's difference could just as well have gone the other way. So flip the signs in
    every possible way and count how often the total gets at least as far from zero. This treats
    each bot as one observation: its 120 games say a lot about the bot, but only one thing about
    the run.
    """
    seen = abs(sum(differences))
    totals = [
        abs(sum(sign * d for sign, d in zip(signs, differences, strict=True)))
        for signs in product((1, -1), repeat=len(differences))
    ]
    return sum(total >= seen for total in totals) / len(totals)


def compare(control: list[BotResult], other: list[BotResult]) -> dict[str, object]:
    differences = [b.after - a.after for a, b in zip(control, other, strict=True)]
    return {"differences": differences, "total": sum(differences), "chance": luck(differences)}


# --- charts ---------------------------------------------------------------------------------


def text(x: float, y: float, words: str, size: int = 12, more: str = "") -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" {more}>{words}</text>'


MUTE = f'fill="{MUTED}"'
MIDDLE, END, BOLD = 'text-anchor="middle"', 'text-anchor="end"', 'font-weight="600"'


def page(height: int, title: str, subtitle: str, body: list[str]) -> str:
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" role="img" '
            f'aria-label="{title}" font-family="system-ui, sans-serif" fill="{INK}">',
            f'<rect width="{WIDTH}" height="{height}" fill="#ffffff"/>',
            text(16, 26, title, 16, BOLD),
            text(16, 46, subtitle, 12, MUTE),
            *body,
            "</svg>\n",
        ]
    )


def label(bot: str) -> str:
    model, _, number = bot.rpartition("-")
    return f"{MODELS[model].split()[-1 if 'Luna' in MODELS[model] else 1]} {number}"


def panels(runs: dict[str, list[BotResult]]) -> tuple[list[str], dict[str, float]]:
    """The row and column names that the first two charts share, and where each column starts."""
    out = []
    starts = {name: LEFT + i * (PANEL + GAP) for i, name in enumerate(runs)}
    for name, x in starts.items():
        out.append(text(x, TOP - 18, RUNS[name], 13, BOLD))
    for row, result in enumerate(next(iter(runs.values()))):
        y = TOP + ROW * (row + 0.5)
        out.append(f'<circle cx="24" cy="{y:.1f}" r="5" fill="{COLORS[result.model]}"/>')
        out.append(text(38, y + 4, label(result.bot), 12))
    return out, starts


def draw_exam(runs: dict[str, list[BotResult]]) -> str:
    out, starts = panels(runs)
    rows = len(next(iter(runs.values())))
    bottom = TOP + ROW * rows
    for name, left in starts.items():
        games = runs[name][0].games
        for tick in range(0, games + 1, games // 4):
            x = left + PANEL * tick / games
            out.append(f'<path d="M{x:.1f} {TOP}V{bottom}" stroke="{GRID}"/>')
            out.append(text(x, bottom + 16, str(tick), 11, f"{MUTE} {MIDDLE}"))
        for row, r in enumerate(runs[name]):
            y = TOP + ROW * (row + 0.5)
            x0, x1 = (left + PANEL * won / games for won in (r.before, r.after))
            color = COLORS[r.model]
            clear = r.gain and r.chance < CLEAR
            out.append(f'<path d="M{x0:.1f} {y}H{x1:.1f}" stroke="{color}" stroke-width="2"/>')
            out.append(f'<circle cx="{x0:.1f}" cy="{y}" r="3" fill="{MUTED}"/>')
            out.append(
                f'<circle cx="{x1:.1f}" cy="{y}" r="5" fill="{color if clear else "#ffffff"}" '
                f'stroke="{color}" stroke-width="2"/>'
            )
            out.append(text(x0 - 9, y + 4, str(r.before), 11, f"{MUTE} {END}"))
            out.append(text(x1 + 10, y + 4, str(r.after), 12, BOLD))
    y = bottom + 42
    out += [
        f'<circle cx="24" cy="{y - 4}" r="3" fill="{MUTED}"/>',
        text(34, y, "at the start", 12, MUTE),
        f'<circle cx="126" cy="{y - 4}" r="5" fill="{INK}"/>',
        text(138, y, "after 5 generations, clearly stronger", 12, MUTE),
        f'<circle cx="370" cy="{y - 4}" r="5" fill="#ffffff" stroke="{INK}" stroke-width="2"/>',
        text(382, y, "no clear difference", 12, MUTE),
    ]
    games = next(iter(runs.values()))[0].games
    return page(
        bottom + 60,
        "Most bots got stronger against opponents they had never met",
        f"Exam games won, out of {games}, by each bot's first and last version",
        out,
    )


def draw_rewrites(runs: dict[str, list[BotResult]]) -> str:
    out, starts = panels(runs)
    results = next(iter(runs.values()))
    bottom = TOP + ROW * len(results)
    generations = len(results[0].generations)
    step = PANEL / generations
    for name, left in starts.items():
        kept, tested = kept_of(runs[name])
        out.append(text(left + PANEL, TOP - 18, f"{kept} of {tested} kept", 12, f"{MUTE} {END}"))
        for generation in range(generations):
            x = left + step * (generation + 0.5)
            out.append(text(x, bottom + 16, str(generation + 1), 11, f"{MUTE} {MIDDLE}"))
        for row, r in enumerate(runs[name]):
            y = TOP + ROW * row + 4
            for column, what in enumerate(r.generations):
                x = left + step * column + 2
                box = f'x="{x:.1f}" y="{y}" width="{step - 4:.1f}" height="{ROW - 8}" rx="4"'
                if what == "kept":
                    out.append(f'<rect {box} fill="{COLORS[r.model]}"/>')
                elif what == "no losses":
                    middle = x + step / 2 - 2
                    out.append(text(middle, y + 15, "–", 13, f"{MUTE} {MIDDLE}"))
                else:
                    out.append(f'<rect {box} fill="{GRID}"/>')
    y = bottom + 42
    out += [
        *(
            f'<rect x="{16 + 13 * i}" y="{y - 11}" width="11" height="14" rx="3" fill="{color}"/>'
            for i, color in enumerate(COLORS.values())
        ),
        text(48, y, "kept", 12, MUTE),
        f'<rect x="96" y="{y - 11}" width="24" height="14" rx="3" fill="{GRID}"/>',
        text(128, y, "rejected", 12, MUTE),
        text(200, y, "–", 13, MUTE),
        text(216, y, "lost no matches, so nothing to learn from", 12, MUTE),
    ]
    return page(
        bottom + 60,
        "Most of the rewrites that were kept came in the first three generations",
        "What happened to each bot's rewrite in generations 1 to 5",
        out,
    )


def draw_cost(runs: dict[str, list[BotResult]]) -> str:
    left, right, top, bottom = 60, 540, 76, 330
    results = [r for group in runs.values() for r in group]
    most_cents = max(r.cents for r in results) * 1.08
    low = 20 * (min(0, *(r.gain for r in results)) // 20)
    high = 20 * (max(r.gain for r in results) // 20 + 1)

    def x(cents: float) -> float:
        return left + (right - left) * cents / most_cents

    def y(gain: float) -> float:
        return bottom - (bottom - top) * (gain - low) / (high - low)

    out = []
    for gain in range(low, high + 1, 20):
        out.append(f'<path d="M{left} {y(gain):.1f}H{right}" stroke="{GRID}"/>')
        out.append(text(left - 8, y(gain) + 4, str(gain), 11, f"{MUTE} {END}"))
    for tenth in range(0, int(most_cents * 10) + 1, 5):
        words = f"{tenth / 10:g}¢"
        out.append(text(x(tenth / 10), bottom + 18, words, 11, f"{MUTE} {MIDDLE}"))
    out.append(
        text((left + right) / 2, bottom + 38, "cost of 5 generations", 12, f"{MUTE} {MIDDLE}")
    )
    for i, (model, name) in enumerate(MODELS.items()):
        total = totals([r for r in results if r.model == model])
        cents, gain = total["cents"] / total["bots"], total["gain"] / total["bots"]
        color, px, py = COLORS[model], x(cents), y(gain)
        out.append(
            f'<path d="M{px - 14:.1f} {py:.1f}h28m-14 -14v28" stroke="{color}" stroke-width="3"/>'
        )
        ty = top + 24 + 84 * i
        out += [
            f'<circle cx="{right + 34}" cy="{ty - 4}" r="5" fill="{color}"/>',
            text(right + 46, ty, name, 13, BOLD),
            text(right + 46, ty + 18, f"+{gain:.0f} games for {cents:.2f}¢", 12, MUTE),
            text(right + 46, ty + 36, "on average", 12, MUTE),
        ]
    for r in results:
        place = f'cx="{x(r.cents):.1f}" cy="{y(r.gain):.1f}"'
        out.append(
            f'<circle {place} r="5" fill="{COLORS[r.model]}" stroke="#ffffff" stroke-width="2"/>'
        )
    ty = top + 24 + 84 * len(MODELS)
    out += [
        f'<path d="M{right + 28} {ty - 4}h12m-6 -6v12" stroke="{INK}" stroke-width="2"/>',
        text(right + 46, ty, "average", 12, MUTE),
    ]
    return page(
        390,
        "Both models improved their bots about equally, but Luna's rewrites cost less",
        "Extra exam games won. Each dot is one bot in one run",
        out,
    )


# --- numbers --------------------------------------------------------------------------------


def kept_of(results: list[BotResult]) -> tuple[int, int]:
    outcomes = [what for r in results for what in r.generations]
    return outcomes.count("kept"), outcomes.count("kept") + outcomes.count("rejected")


def totals(results: list[BotResult]) -> dict[str, float]:
    kept, tested = kept_of(results)
    return {
        "bots": len(results),
        "gain": sum(r.gain for r in results),
        "after": sum(r.after for r in results),
        "cents": sum(r.cents for r in results),
        "kept": kept,
        "tested": tested,
        "replies": sum(r.replies for r in results),
        "failed_replies": sum(len(r.problems) for r in results),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="where experiments.py put its databases")
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    runs = {}
    for name in RUNS:
        database = args.folder / f"{name}.db"
        if not database.exists():
            raise SystemExit(f"{database} is missing; run scripts/experiments.py first")
        with Store(database) as store:
            runs[name] = read_run(store)
    runs = fill_unchanged(runs)

    everything = [r for results in runs.values() for r in results]
    numbers = {
        "runs": {name: totals(results) for name, results in runs.items()},
        "models": {m: totals([r for r in everything if r.model == m]) for m in MODELS},
        "against_control": {
            name: compare(runs["control"], runs[name]) for name in RUNS if name != "control"
        },
    }
    args.out.mkdir(parents=True, exist_ok=True)
    charts = {"exam": draw_exam, "rewrites": draw_rewrites, "cost": draw_cost}
    for name, draw in charts.items():
        (args.out / f"{name}.svg").write_text(draw(runs), encoding="utf-8")
    bots = {name: [r._asdict() for r in results] for name, results in runs.items()}
    data = json.dumps({**numbers, "bots": bots}, indent=1)
    (args.out / "results.json").write_text(data + "\n", encoding="utf-8")
    print(json.dumps(numbers, indent=1))


if __name__ == "__main__":
    main()
