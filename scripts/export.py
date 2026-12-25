"""Turn the arena's database into small JSON files for the website.

    uv run python scripts/export.py data/arena.db web/public/data

The website has no server and no database: these files are all it ever reads. That makes it free to
host and impossible to break in to. Run this again after a season to update it.

    site.json           the numbers on the front page
    leaderboard.json    the latest season, best first, with everyone's results against each other
    bots.json           every bot that a model wrote, with all its versions, but without the code
    code/<bot>.json     the code of those versions, only loaded when somebody opens one
    experiments.json    how the bots did in each experiment
    replays.json        which matches can be watched, and why each one is worth it
    replays/<id>.json   one match
"""

from __future__ import annotations

import argparse
import ast
import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from arena.tournament.gate import wins_needed
from arena.tournament.season import Standing, standings
from arena.tournament.store import BotVersion, MatchRecord, Store

CONTENDERS = 12  # only matches between the best versions are considered for watching
PER_KIND = 5


def compact_replay(replay: dict[str, Any]) -> dict[str, Any]:
    """Only what is needed to draw the match, in about a third of the space.

    A cell is one number, x + y * width. Paint is cell * 2 + owner, and units are flat groups of
    four: id, owner, x, y.
    """
    width = replay["config"]["width"]

    def small(frame: dict[str, Any]) -> dict[str, Any]:
        return {
            "u": [value for unit in frame["units"] for value in unit],
            "p": [(x + y * width) * 2 + owner for x, y, owner in frame["painted"]],
            "e": [x + y * width for x, y in frame["energy_cells"]],
            "n": frame["energy"],
        }

    return {
        "width": width,
        "height": replay["config"]["height"],
        "frames": [small(frame) for frame in (replay["initial"], *replay["turns"])],
    }


def leads(replay: dict[str, Any]) -> list[int]:
    """Player 0's painted cells minus player 1's, after every turn."""
    owners: dict[tuple[int, int], int] = {}
    result = []
    lead = 0
    for frame in (replay["initial"], *replay["turns"]):
        for x, y, owner in frame["painted"]:
            before = owners.get((x, y))
            lead += (owner == 0) - (owner == 1) - (before == 0) + (before == 1)
            owners[x, y] = owner
        result.append(lead)
    return result


def split_notes(notes: str) -> dict[str, str]:
    """A model's notes as {"hypothesis": ..., "change": ...}, or {"strategy": ...} for a first
    version."""
    text = " ".join(notes.split())
    found = re.fullmatch(r"Hypothesis:\s*(.*?)(?:\s*Change:\s*(.*))?", text)
    if not found:
        return {"strategy": text}
    return {"hypothesis": found[1], "change": found[2] or ""}


def describe(code: str) -> str:
    """The first sentence of a bot's own description, or nothing if it has none."""
    text = " ".join((ast.get_docstring(ast.parse(code)) or "").split())
    return re.split(r"(?<=\.)\s", text)[0]


def head_to_head(matches: list[MatchRecord], ids: list[int]) -> dict[int, list[list[int] | None]]:
    """For each version its [wins, draws, losses] against every other one, in the order of `ids`.
    None where two never met, so also against itself."""
    results: dict[tuple[int, int], list[int]] = {}
    for match in matches:
        for side, version in enumerate(match.versions):
            record = results.setdefault((version, match.versions[1 - side]), [0, 0, 0])
            record[1 if match.winner is None else 0 if match.winner == side else 2] += 1
    return {version: [results.get((version, other)) for other in ids] for version in ids}


def bot_history(store: Store, bot: str) -> dict[str, Any]:
    versions = store.versions(bot)
    verdicts = store.verdicts(bot)
    current = store.current(bot)
    numbers = {version.id: version.number for version in versions}

    def one(version: BotVersion) -> dict[str, Any]:
        verdict = verdicts.get(version.id)
        return {
            "version": version.number,
            "parent": numbers.get(version.parent_id),
            **split_notes(version.notes),
            "verdict": {**verdict._asdict(), "needed": wins_needed(verdict.wins + verdict.losses)}
            if verdict
            else None,
        }

    return {
        "bot": bot,
        "author": versions[0].author,
        "current": current.number if current else None,
        "versions": [one(version) for version in versions],
    }


def pick_replays(store: Store, season: int, table: list[Standing]) -> list[dict[str, Any]]:
    """The matches most worth watching, each with the reason."""
    best = {s.version.id: rank for rank, s in enumerate(table[:CONTENDERS])}
    decided: list[tuple[MatchRecord, dict[str, Any], list[int]]] = []
    for match in store.matches(season):
        if match.winner is None or match.forfeits or not set(match.versions) <= set(best):
            continue
        if replay := store.replay(match.id):
            decided.append((match, replay, leads(replay)))

    def deficit(item: tuple[MatchRecord, dict[str, Any], list[int]]) -> int:
        match, _, lead = item
        return max(-x if match.winner == 0 else x for x in lead[50:])

    def swings(item: tuple[MatchRecord, dict[str, Any], list[int]]) -> int:
        signs = [x > 0 for x in item[2][20:] if x]
        return sum(a != b for a, b in zip(signs, signs[1:], strict=False))

    def upset(item: tuple[MatchRecord, dict[str, Any], list[int]]) -> int:
        match = item[0]
        winner, loser = match.versions[match.winner], match.versions[1 - match.winner]
        return best[winner] - best[loser]

    def same_bot(item: tuple[MatchRecord, dict[str, Any], list[int]]) -> int:
        a, b = (store.version(version_id) for version_id in item[0].versions)
        return abs(a.number - b.number) if a.bot == b.bot else -1

    kinds = [
        ("comeback", deficit, lambda n: f"The winner was once {n} cells behind"),
        ("closest", swings, lambda n: f"The lead changed {n} times"),
        ("upset", upset, lambda n: f"The winner ranks {n} places below the loser"),
        ("evolution", same_bot, lambda n: "One bot against an older version of itself"),
    ]
    picked: list[dict[str, Any]] = []
    pairs: set[frozenset[int]] = set()
    for kind, value, reason in kinds:
        found = 0
        for item in sorted(decided, key=value, reverse=True):
            match, replay, _ = item
            pair = frozenset(match.versions)
            if found == PER_KIND or value(item) <= 0:
                break
            if pair in pairs:  # every match on the site should be a different one
                continue
            pairs.add(pair)
            found += 1
            picked.append(
                {"match": match, "replay": replay, "kind": kind, "reason": reason(value(item))}
            )
    return picked


def export(store: Store, out: Path) -> None:
    season = store.last_rated_season()
    if season is None:
        raise ValueError("there is no finished season to export")
    table = standings(store, season)

    def save(name: str, value: Any) -> None:
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, separators=(",", ":")) + "\n", encoding="utf-8")

    def player(version: BotVersion) -> dict[str, Any]:
        return {"bot": version.bot, "version": version.number, "author": version.author}

    against = head_to_head(store.matches(season), [s.version.id for s in table])
    save(
        "leaderboard.json",
        [
            {
                **player(s.version),
                "score": round(s.rating.score, 1),
                "skill": round(s.rating.mu, 1),
                "uncertainty": round(s.rating.sigma, 1),
                "wins": s.wins,
                "draws": s.draws,
                "losses": s.losses,
                "about": describe(s.version.code) if s.version.author == "human" else "",
                "against": against[s.version.id],
            }
            for s in table
        ],
    )

    names = sorted({s.version.bot for s in table if s.version.author != "human"})
    bots = [bot_history(store, name) for name in names]
    save("bots.json", bots)
    for name in names:
        save(f"code/{name}.json", {v.number: v.code for v in store.versions(name)})

    index = []
    for pick in pick_replays(store, season, table):
        match = pick["match"]
        about = {
            "id": match.id,
            "kind": pick["kind"],
            "reason": pick["reason"],
            "players": [player(store.version(version_id)) for version_id in match.versions],
            "scores": list(match.scores),
            "winner": match.winner,
        }
        index.append(about)
        save(f"replays/{match.id}.json", {**about, **compact_replay(pick["replay"])})
    save("replays.json", index)

    calls = store.calls()
    judged = [v["verdict"] for bot in bots for v in bot["versions"] if v["verdict"]]
    save(
        "site.json",
        {
            "matches": sum(len(store.matches(n)) for n in _seasons(store)),
            "versions": sum(len(bot["versions"]) for bot in bots),
            "rewrites": len(judged),
            "kept": sum(verdict["accepted"] for verdict in judged),
            "requests": len(calls),
            "cost": round(sum(call.cost or 0 for call in calls), 4),
        },
    )


def experiments(results: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """What the website shows from the file that scripts/plot_experiments.py writes."""
    keys = ("bot", "model", "generations", "games", "before", "after", "chance", "cents")
    return {
        run: [{key: bot[key] for key in keys} for bot in bots]
        for run, bots in results["bots"].items()
    }


def _seasons(store: Store) -> Iterable[int]:
    return range(1, store.next_season())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("database", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--experiments", type=Path, default=Path("docs/experiments/results.json"), metavar="FILE"
    )
    args = parser.parse_args()
    if not args.database.exists():
        raise SystemExit(f"{args.database} doesn't exist")
    with Store(args.database) as store:
        export(store, args.out)
    results = json.loads(args.experiments.read_text(encoding="utf-8"))
    text = json.dumps(experiments(results), separators=(",", ":"))
    (args.out / "experiments.json").write_text(text + "\n", encoding="utf-8")
    files = [path for path in args.out.rglob("*.json")]
    print(f"{len(files)} files, {sum(path.stat().st_size for path in files) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
