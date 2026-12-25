import contextlib
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from arena.agents.checks import MAX_CODE_CHARS
from arena.agents.draft import (
    MAX_STRATEGY_CHARS,
    BotDraft,
    DraftError,
    read_draft,
    read_revision,
)
from arena.agents.llm import Reply
from arena.agents.prompt import first_messages

BOTS_DIR = Path(__file__).parent.parent / "bots"
CODE = "def act(obs):\n    return {}\n"


def reply(text, truncated=False):
    return Reply(text=text, truncated=truncated, input_tokens=1, output_tokens=1, cost=0.0)


def block(code=CODE, language="python"):
    return f"```{language}\n{code}```"


# --- the prompt -----------------------------------------------------------------------------


def test_the_prompt_contains_the_rules_the_format_and_the_example():
    system, user = first_messages()
    assert (system["role"], user["role"]) == ("system", "user")
    text = user["content"]
    for expected in ("Territory — Game Rules", "# Bot API", "def act(obs", "# Your task"):
        assert expected in text
    assert (BOTS_DIR / "random_bot.py").read_text().strip() in text


def test_the_prompt_does_not_give_away_any_other_bot():
    text = " ".join(message["content"] for message in first_messages())
    others = {path.stem for path in BOTS_DIR.glob("*_bot.py")} - {"random_bot"}
    assert len(others) == 9
    for name in others:
        assert name not in text and name.removesuffix("_bot") not in text.lower()


def test_the_prompts_own_example_would_be_accepted():
    code = (BOTS_DIR / "random_bot.py").read_text()
    assert read_draft(reply(block(code))).code == code


# --- finding the bot in a reply -------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        f"I paint.\n\n{block()}",
        f"I paint.\n{block(language='py')}\nGood luck!",
        f"I paint.\n{block(language='')}",
        f"I paint.\n{block()}".replace("\n", "\r\n"),
        f"<think>Maybe:\n{block('x = 1' * 99)}</think>I paint.\n{block()}",
        f"I paint.\n{block('x = 1' + chr(10))}\nThe full bot:\n{block()}",
    ],
    ids=["normal", "text after", "no language", "windows lines", "thinking", "extra block"],
)
def test_the_bot_is_found(text):
    assert read_draft(reply(text)) == BotDraft(strategy="I paint.", code=CODE)


def test_a_missing_or_long_strategy_is_no_reason_to_refuse():
    assert read_draft(reply(block())).strategy == ""
    long = read_draft(reply("x" * 5000 + "\n" + block()))
    assert len(long.strategy) == MAX_STRATEGY_CHARS


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("Sorry, I can't.", "no complete ```python code block"),
        ("", "no complete"),
        (f"```python\n{CODE}", "no complete"),  # never closed
        (block("def act(obs)\n    return {}\n"), "syntax error on line 1"),
        (block("def play(obs):\n    return {}\n"), "must define a function act"),
        (block("class Bot:\n    def act(self, obs):\n        return {}\n"), "at the top level"),
        (block("async def act(obs):\n    return {}\n"), "must define a function act"),
        (block("def act():\n    return {}\n"), "exactly one argument"),
        (block("def act(obs, state):\n    return {}\n"), "exactly one argument"),
        (block("def act(obs, *, state):\n    return {}\n"), "exactly one argument"),
        (block(CODE + "#" * MAX_CODE_CHARS + "\n"), "longer than"),
        (block(CODE + "x = '\ud800'\n"), "can't be read"),
        (block("(" * 5000 + "\n"), "the code"),
    ],
)
def test_problems_are_explained(text, problem):
    with pytest.raises(DraftError, match=problem) as caught:
        read_draft(reply(text))
    assert len(str(caught.value)) < 300  # short enough to send back


def test_a_cut_off_reply_is_refused_even_if_it_looks_complete():
    with pytest.raises(DraftError, match="cut off"):
        read_draft(reply(block(), truncated=True))


@pytest.mark.parametrize("arguments", ["obs", "obs, memory={}", "*args", "obs, /", "obs, *, x=1"])
def test_every_way_to_accept_one_argument_is_fine(arguments):
    read_draft(reply(block(f"def act({arguments}):\n    return {{}}\n")))


def test_the_code_is_not_run():
    read_draft(reply(block("raise SystemExit('this code was run')\n" + CODE)))


def test_a_draft_cannot_be_made_with_bad_code():
    with pytest.raises(ValidationError):
        BotDraft(strategy="", code="nonsense(")


@given(
    st.text(
        alphabet=st.sampled_from("`\n def act(obs):python<think>/\\'\"\x00\ud800#")
        | st.characters()
    )
)
def test_no_reply_can_break_it(text):
    for candidate in (text, block(text), block(text + "\n")):
        with contextlib.suppress(DraftError):
            read_draft(reply(candidate))


# --- new versions of a bot ------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Hypothesis: I get stuck.\n\nChange: I walk around.\n",
        "**Hypothesis:** I get stuck.\n**Change:** I walk around.\n",
        "**Hypothesis**: I get stuck.\n- **Change**: I walk around.\n",
        "## Hypothesis\n\nI get stuck.\n\n## Change\n\nI walk around.\n",
        "Here you go!\nHYPOTHESIS: I get stuck.\nchange: I walk around.\n",
    ],
)
def test_hypothesis_and_change_are_found(text):
    draft = read_revision(reply(text + block()))
    assert (draft.hypothesis, draft.change, draft.code) == ("I get stuck.", "I walk around.", CODE)
    assert draft.notes == "Hypothesis: I get stuck.\nChange: I walk around."


def test_a_sentence_that_mentions_a_change_is_not_a_heading():
    draft = read_revision(reply("Hypothesis: I lose.\nChange is needed.\n" + block()))
    assert draft.hypothesis == "I lose.\nChange is needed."
    assert draft.notes == "Hypothesis: I lose.\nChange is needed."


@pytest.mark.parametrize("text", ["", "I fixed it.\n", "Hypothesis:\nChange: I walk around.\n"])
def test_a_new_version_needs_a_hypothesis(text):
    with pytest.raises(DraftError, match="must start with 'Hypothesis:'"):
        read_revision(reply(text + block()))


def test_a_new_version_gets_the_same_code_check():
    with pytest.raises(DraftError, match="syntax error"):
        read_revision(reply("Hypothesis: x\n" + block("def act(obs)\n")))
