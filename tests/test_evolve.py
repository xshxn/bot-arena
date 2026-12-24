"""The model, the matches and the verdicts are all fake here: this is about the order of things,
and about continuing after an interruption."""

from functools import partial

import pytest

from arena import cli
from arena.agents import evolve as evolve_module
from arena.agents import llm as llm_module
from arena.agents.evolve import evolve, is_finished, start, summary
from arena.agents.llm import LLMError, MeteredLLM, Reply
from arena.agents.writer import MAX_TRIES, revise_bot
from arena.engine.state import GameConfig
from arena.match import run_match
from arena.tournament import season as season_module
from arena.tournament.store import Rating, Store, Verdict

TINY = GameConfig(width=10, height=10, max_turns=20)


def always_east(obs):
    return {"moves": {str(u["id"]): "E" for u in obs["units"] if u["owner"] == obs["player"]}}


def fake_play_all(jobs, workers=None, config=None):
    """The version with the lower id wins, so the bots that evolve always lose to the field."""
    for job in jobs:
        bots = [lambda obs: {}, lambda obs: {}]
        bots[job.versions.index(min(job.versions, key=lambda v: v.id))] = always_east
        yield job, run_match(tuple(bots), seed=job.seed, config=TINY)


class FakeClient:
    """Writes a different bot every time. `fail_at` makes one request fail."""

    def __init__(
        self, fail_at=None, text="Hypothesis: h{n}.\n```python\ndef act(obs): return {n}\n```"
    ):
        self.count = 0
        self.fail_at = fail_at
        self.text = text
        self.prompts = []

    def complete(self, model, messages):
        self.count += 1
        if self.count == self.fail_at:
            raise LLMError("bad key")
        self.prompts.append(messages[1]["content"])
        return Reply(self.text.replace("{n}", str(self.count)), False, 1, 1, 0.001)


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A finished season with two bots by a model and two by humans."""
    judged = []

    def judge(old, new, others, **options):
        assert new.parent_id == old.id
        judged.append((new.bot, new.number, old.number))
        world.others.append([v.bot for v in others])
        world.versions.append(others)
        world.strict.append(options["must_improve"])
        if len(judged) == world.stop_at:
            raise KeyboardInterrupt
        return Verdict(new.number % 2 == 0, f"won {new.number}", 1, 2, 3, 4, 5)

    world = type("World", (), {"stop_at": None, "judged": judged, "path": tmp_path / "arena.db"})
    world.others, world.versions, world.strict = [], [], []
    monkeypatch.setattr(season_module, "play_all", fake_play_all)
    monkeypatch.setattr(evolve_module, "MATCHES_PER_GENERATION", 10)
    monkeypatch.setattr(evolve_module, "judge_version", judge)
    monkeypatch.setattr(evolve_module, "revise_bot", partial(revise_bot, test=lambda code: None))
    with Store(world.path) as store:
        field = [store.add_version(name, name) for name in ("human-1", "human-2")]
        world.bots = [store.add_version(name, name, author="m") for name in ("a", "b")]
        store.save_ratings(1, {v.id: Rating(25, 8, 1) for v in field + world.bots})
        world.store = store
        yield world


def run(world, client, generations=3, said=None):
    store = world.store
    current = store.last_evolution() or start(store, world.bots, generations)
    evolve(store, MeteredLLM(client, store, 1.0), current, (said or []).append)
    return current


def test_every_bot_gets_one_step_in_every_generation(world):
    client = FakeClient()
    this = run(world, client)
    assert is_finished(world.store, this)
    assert client.count == 6
    # Odd versions are rejected, so v3 and v4 are both made from v2.
    assert world.judged == [(b, n, old) for n, old in ((2, 1), (3, 2), (4, 2)) for b in "ab"]
    assert summary(world.store, this) == ["a: v2 x v4   now v4", "b: v2 x v4   now v4"]


def test_each_generation_plays_and_studies_the_current_versions(world):
    client = FakeClient()
    this = run(world, client)
    seasons = [world.store.evolution_season(this.id, g) for g in (1, 2, 3)]
    assert len(set(seasons)) == 3
    for season, number in zip(seasons, (1, 2, 2), strict=True):
        players = {(v.bot, v.number) for v in map(world.store.version, world.store.ratings(season))}
        assert players == {("a", number), ("b", number), ("human-1", 1), ("human-2", 1)}
        # The humans never play each other: nobody needs to know who wins that.
        for match in world.store.matches(season):
            assert {v.bot for v in map(world.store.version, match.versions)} & {"a", "b"}
    # The third prompt for "a" knows what became of its earlier ideas.
    last = client.prompts[4]
    assert "# Your bot (v2)" in last
    assert "h1. Result: kept. It won 2." in last and "h3. Result: rejected. It won 3." in last


def test_a_failed_request_can_be_continued(world):
    with pytest.raises(LLMError):
        run(world, FakeClient(fail_at=4))
    assert not is_finished(world.store, world.store.last_evolution())
    seasons = world.store.next_season()
    client = FakeClient(text="Hypothesis: h.\n```python\ndef act(obs): return 9{n}\n```")
    this = run(world, client)
    assert is_finished(world.store, this)
    assert client.count == 3  # 3 of the 6 were done
    assert world.store.next_season() == seasons + 1  # only the third generation's was missing


def test_an_interrupted_test_is_repeated_without_paying_again(world):
    world.stop_at = 3
    client = FakeClient()
    with pytest.raises(KeyboardInterrupt):
        run(world, client)
    assert client.count == 3
    assert summary(world.store, world.store.last_evolution())[0].startswith("a: v2 ? ?")
    world.stop_at = None
    this = run(world, client)
    assert client.count == 6 and is_finished(world.store, this)
    assert world.judged.count(("a", 3, 2)) == 2
    assert len(world.store.versions("a")) == 4


def test_a_finished_run_has_nothing_left_to_do(world):
    client = FakeClient()
    run(world, client)
    run(world, client)
    assert client.count == 6


def test_a_bot_that_cannot_be_improved_does_not_stop_the_others(world):
    said = []
    client = FakeClient(text="Sorry.")
    this = start(world.store, world.bots, 1)
    evolve(world.store, MeteredLLM(client, world.store, 1.0), this, said.append)
    assert is_finished(world.store, this)
    assert client.count == 2 * MAX_TRIES
    assert summary(world.store, this)[0] == "a: -   now v1"
    assert any("no try gave a working bot" in text for text in said)


def test_a_bot_that_never_loses_is_left_alone(world, monkeypatch):
    champion = world.store.add_version("c", "c", author="m")

    def champion_wins(jobs, workers=None, config=None):
        for job in jobs:
            bots = [lambda obs: {}, lambda obs: {}]
            bots[job.versions.index(champion) if champion in job.versions else 0] = always_east
            yield job, run_match(tuple(bots), seed=job.seed, config=TINY)

    monkeypatch.setattr(season_module, "play_all", champion_wins)
    client = FakeClient()
    this = start(world.store, [champion], 2)
    evolve(world.store, MeteredLLM(client, world.store, 1.0), this)
    assert client.count == 0 and is_finished(world.store, this)


def test_held_out_bots_are_never_met(world):
    store = world.store
    away = store.version(1)
    this = start(store, world.bots, 2, held_out=[away])
    assert this.held_out == (away.id,) and away.id not in this.field
    evolve(store, MeteredLLM(FakeClient(), store, 1.0), this)
    for generation in (1, 2):
        assert away.id not in store.ratings(store.evolution_season(this.id, generation))
    assert all(away.bot not in others for others in world.others)
    with pytest.raises(ValueError, match="can't evolve and be held out"):
        start(store, world.bots, 1, held_out=[world.bots[0]])


@pytest.mark.parametrize("strict", [False, True])
def test_a_strict_run_compares_with_bots_that_never_change(world, strict):
    store = world.store
    this = start(store, world.bots, 3, strict=strict)
    evolve(store, MeteredLLM(FakeClient(), store, 1.0), this)
    assert world.strict == [strict] * 6
    last = world.versions[-1]  # for "b" in the third generation, when "a" is at v2
    assert {v.bot for v in last} == {"human-1", "human-2", "a"}
    assert {v.number for v in last if v.bot == "a"} == {1 if strict else 2}


def test_without_reports_the_models_see_only_results(world):
    client = FakeClient()
    this = start(world.store, world.bots, 1, reports=False)
    evolve(world.store, MeteredLLM(client, world.store, 1.0), this)
    for prompt in client.prompts:
        seen = prompt[prompt.index("last season") : prompt.index("# Your task")]
        assert "It won " in seen and "Painted cells at the end: you " in seen
        assert "energy" not in seen.lower() and "units" not in seen.lower()


def test_settings_survive_a_restart(world):
    start(world.store, world.bots, 1, [world.store.version(1)], strict=True, reports=False)
    with Store(world.path) as again:
        run = again.last_evolution()
    assert (run.strict, run.reports, run.held_out) == (True, False, (1,))
    assert run.starts == tuple(bot.id for bot in world.bots)


def test_what_a_run_needs(world):
    human = world.store.version(1)
    for bots, generations, problem in [
        ([], 1, "one or more"),
        ([world.bots[0]] * 2, 1, "different"),
        ([human], 1, "written by a human"),
        (world.bots, 0, "at least one generation"),
    ]:
        with pytest.raises(ValueError, match=problem):
            start(world.store, bots, generations)
    with Store(":memory:") as empty, pytest.raises(ValueError, match="no finished season"):
        start(empty, [empty.add_version("a", "a", author="m")], 1)


# --- the command ----------------------------------------------------------------------------


def test_the_command_starts_and_continues(world, monkeypatch, capsys):
    monkeypatch.delenv("ARENA_DAILY_LIMIT", raising=False)

    def command(client, *args):
        monkeypatch.setattr(llm_module, "OpenCodeClient", lambda: client)
        code = cli.main(["evolve", *args, "--db", str(world.path)])
        return code, *capsys.readouterr()

    code, _, err = command(FakeClient())
    assert code == 2 and "which bots" in err

    code, out, err = command(FakeClient(fail_at=2), "a", "b", "--generations", "2")
    assert code == 2 and "arena evolve" in err and "KEPT" in out

    code, _, err = command(FakeClient(), "a", "b", "--strict")
    assert code == 2 and "keeps the settings" in err

    code, _, err = command(FakeClient(), "a")
    assert code == 2 and "a, b" in err  # another run isn't finished

    client = FakeClient(text="Hypothesis: h.\n```python\ndef act(obs): return 7{n}\n```")
    code, out, _ = command(client)
    assert code == 0 and "a: v2 x   now v2" in out
    assert client.count == 3

    code, _, err = command(FakeClient())
    assert code == 2 and "which bots" in err  # nothing is left to continue
