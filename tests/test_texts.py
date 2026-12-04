# SPDX-License-Identifier: Apache-2.0
"""What a turn's text matches: anywhere in it, or the whole of it."""

import pytest

import waldiez
from tests.conftest import put, read
from tests.test_agent import REVIEW
from waldiez.flow import FlowError
from waldiez.flow.model import TextContains, TextEquals
from waldiez.flow.texts import bare, says


@pytest.mark.parametrize(
    ("text", "left"),
    [
        ("  Bye!  ", "Bye"),
        ("«quit»", "quit"),
        ("¿exit?", "exit"),
        ("don't.", "don't"),  # inside is kept
        ("...", ""),
        ("", ""),
    ],
)
def test_bare_leaves_out_the_whitespace_and_punctuation_around(text: str, left: str) -> None:
    assert bare(text) == left


@pytest.mark.parametrize(
    ("said", "holds"),
    [("exit", True), ("Exit!", True), (" EXIT. ", True), ("I can't find the exit", False)],
)
def test_text_equals_is_the_whole_turn(said: str, holds: bool) -> None:  # noqa: FBT001
    assert says(said, TextEquals(kind="text_equals", text="exit")) is holds
    assert says(said, TextContains(kind="text_contains", text="exit")) is not (said == "")


def test_case_counts_only_when_asked() -> None:
    sensitive = TextEquals(kind="text_equals", text="Bye", case_sensitive=True)
    assert says("Bye!", sensitive)
    assert not says("bye!", sensitive)
    assert says("ok BYE", TextContains(kind="text_contains", text="bye"))
    assert not says("ok BYE", TextContains(kind="text_contains", text="bye", case_sensitive=True))
    assert says("straße", TextEquals(kind="text_equals", text="STRASSE"))  # folded, not lowered


def test_a_text_equals_of_only_punctuation_is_refused() -> None:
    raw = read(REVIEW)
    put(
        raw,
        "conversations.review.routing.transitions.0.when.of.1",
        {"kind": "text_equals", "text": " ?! "},
    )
    with pytest.raises(FlowError) as caught:
        _ = waldiez.load(raw)
    [problem] = caught.value.problems
    assert problem.pointer == "/conversations/review/routing/transitions/0/when/of/1/text"
    assert "only whitespace and punctuation" in problem.message
