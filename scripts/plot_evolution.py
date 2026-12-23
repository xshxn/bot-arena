"""Draw how the bots' ratings changed during the latest evolution run, as an SVG for the README.

First rate every version that was kept in one season, so they are all on the same scale:

    uv run arena season bots/*.py gpt-6-luna-1@1 gpt-6-luna-1@2 ... --matches 1800
    uv run python scripts/plot_evolution.py docs/evolution.svg
"""

from __future__ import annotations

import argparse
from pathlib import Path

from arena.tournament.store import Evolution, Store

WIDTH, HEIGHT = 760, 400
LEFT, RIGHT, TOP, BOTTOM = 48, 590, 64, 350
INK, MUTED, GRID = "#1f2933", "#5f6c7b", "#e3e7eb"
COLORS = {"gpt-6-luna": "#1d5fa8", "claude-haiku-5-5": "#c2571a"}
REFERENCES = ("collector_bot", "greedy_bot")  # hand-written bots to compare with
LABEL_GAP = 16


def lineages(store: Store, run: Evolution, season: int) -> dict[str, list[float]]:
    """For each bot, the rating of the version in use before generation 1 and after each one."""
    ratings = store.ratings(season)
    steps = store.steps(run.id)
    result = {}
    for bot in run.bots:
        verdicts = store.verdicts(bot)
        current = store.versions(bot)[0].id
        scores = [ratings[current].score]
        for generation in range(1, run.generations + 1):
            new = steps[generation, bot].version_id
            if new is not None and verdicts[new].accepted:
                current = new
            scores.append(ratings[current].score)
        result[bot] = scores
    return result


def spread(positions: dict[str, float]) -> dict[str, float]:
    """Move labels apart until none overlap."""
    placed: dict[str, float] = {}
    last = float("-inf")
    for name, y in sorted(positions.items(), key=lambda item: item[1]):
        last = max(y, last + LABEL_GAP)
        placed[name] = last
    return placed


def draw(lines: dict[str, list[float]], references: dict[str, float]) -> str:
    values = [v for scores in lines.values() for v in scores] + list(references.values())
    low, high = 5 * (min(values) // 5), 5 * (max(values) // 5 + 1)
    generations = len(next(iter(lines.values()))) - 1

    def x(generation: float) -> float:
        return LEFT + (RIGHT - LEFT) * generation / generations

    def y(score: float) -> float:
        return BOTTOM - (BOTTOM - TOP) * (score - low) / (high - low)

    def text(px: float, py: float, words: str, size: int = 12, more: str = "") -> str:
        return f'<text x="{px:.1f}" y="{py:.1f}" font-size="{size}" {more}>{words}</text>'

    muted, middle = f'fill="{MUTED}"', 'text-anchor="middle"'
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" '
        f'aria-label="Rating of each bot by generation" font-family="system-ui, sans-serif" '
        f'fill="{INK}">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#ffffff"/>',
        text(LEFT, 24, "Rating of the version in use after each generation", 15),
        text(LEFT, 43, "Each dot after the start is a new version that passed its test", 12, muted),
    ]
    for score in range(int(low), int(high) + 1, 5):
        out.append(f'<path d="M{LEFT} {y(score):.1f}H{RIGHT}" stroke="{GRID}"/>')
        out.append(text(LEFT - 8, y(score) + 4, str(score), 11, f'{muted} text-anchor="end"'))
    for generation in range(generations + 1):
        label = str(generation) if generation else "start"
        out.append(text(x(generation), BOTTOM + 18, label, 11, f"{muted} {middle}"))
    out.append(text((LEFT + RIGHT) / 2, BOTTOM + 38, "generation", 12, f"{muted} {middle}"))

    ends = {name: y(score) for name, score in references.items()}
    ends |= {name: y(scores[-1]) for name, scores in lines.items()}
    labels = spread(ends)
    for score in references.values():
        out.append(
            f'<path d="M{LEFT} {y(score):.1f}H{RIGHT}" stroke="{MUTED}" stroke-dasharray="2 4"/>'
        )
    for bot, scores in lines.items():
        model, _, number = bot.rpartition("-")
        color = COLORS.get(model, INK)
        dash = "" if number == "1" else ' stroke-dasharray="8 4"'
        path = f"M{x(0):.1f} {y(scores[0]):.1f}"
        dots = [(0, scores[0])]
        for generation in range(1, generations + 1):
            path += f"H{x(generation):.1f}V{y(scores[generation]):.1f}"
            if scores[generation] != scores[generation - 1]:
                dots.append((generation, scores[generation]))
        out.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2"{dash}/>')
        out.extend(
            f'<circle cx="{x(g):.1f}" cy="{y(s):.1f}" r="4.5" fill="{color}" stroke="#ffffff" '
            f'stroke-width="2"/>'
            for g, s in dots
        )
    for name, label_y in labels.items():
        score = references[name] if name in references else lines[name][-1]
        out.append(
            f'<path d="M{RIGHT + 6} {ends[name]:.1f}L{RIGHT + 16} {label_y:.1f}" '
            f'stroke="{COLORS.get(name.rpartition("-")[0], MUTED)}"/>'
        )
        style = muted if name in references else ""
        out.append(text(RIGHT + 20, label_y + 4, f"{name}  {score:.1f}", 12, style))
    return "\n".join([*out, "</svg>\n"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--db", type=Path, default=Path("data/arena.db"))
    parser.add_argument("--season", type=int, help="default: the latest finished season")
    args = parser.parse_args()
    with Store(args.db) as store:
        run, season = store.last_evolution(), args.season or store.last_rated_season()
        if run is None or season is None:
            raise SystemExit("there is no evolution run or no finished season")
        lines = lineages(store, run, season)
        ratings = store.ratings(season)
        references = {
            name: ratings[version.id].score
            for name in REFERENCES
            if (version := store.current(name)) and version.id in ratings
        }
    args.out.write_text(draw(lines, references), encoding="utf-8")
    for bot, scores in lines.items():
        print(bot, " ".join(f"{score:.1f}" for score in scores))


if __name__ == "__main__":
    main()
