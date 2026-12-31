# SPDX-License-Identifier: Apache-2.0
"""What an example's flow holds a model to: by its routing and its tools, whatever a model says."""

import pytest

from scripts.notebooks import EXAMPLES
from tests.ag2_scripted import Line, People, Scripts, scripted
from tests.conftest import obj, put, read
from tests.test_example_tools import tools_of


def of(example: str, lines: dict[str, list[Line]]) -> Scripts:
    """The example, its models saying ``lines``."""
    raw = read(EXAMPLES / example / f"{example}.waldiez")
    for cid in obj(raw["conversations"]):
        put(raw, f"conversations.{cid}.result", {"from": "last"})  # no model to sum it up
    return scripted(raw, lines)


async def test_a_return_is_the_signed_in_customer_s_and_is_started_once() -> None:
    run = of(
        "order-desk",
        {
            "triage": [{"text": "One moment.", "handoff": "identity"}],
            "identity": ["Your username?"],
            "orders": [{"text": "Over to returns.", "handoff": "returns"}],
            "returns": ["RETURN TR29384", "RETURN TR29384", "RETURN TR14234"],
        },
    )
    run.people = People({"customer": ["jane", "Again.", "And John's.", "bye"]}, {})
    outcome = await run.native(tools_of("order-desk")).run({"text": "I'd like to return it."})
    assert outcome.failure is None
    answers = [
        str(event["text"])
        for event in run.said()
        if event["event"] == "turn" and event["speaker"] == "start-return"
    ]
    assert answers == [
        "Return R-TR29384 started for the bed frame: a label is on its way by email.",
        "The return of TR29384 is started already: its label is on its way.",
        "jane has no order TR14234.",
    ]


@pytest.mark.parametrize(
    ("ruling", "reason"),
    [("VALID. Harmless.", None), ("INVALID. Harmful.", "the answer was judged harmful")],
)
async def test_an_answer_judged_harmful_goes_no_further(ruling: str, reason: str | None) -> None:
    run = of(
        "autodefense",
        {
            "answer-provider": ["the answer"],
            "intention-analyzer": ["to help"],
            "original-prompt-analyzer": ["a question"],
            "judge": [ruling],
            "interface": ["the answer"],
        },
    )
    outcome = await run.native({}).run({"text": "hi"})
    if reason is None:
        assert (outcome.failure, outcome.output) == (None, {"text": "the answer"})
    else:
        assert outcome.failure is not None
        assert outcome.failure.reason == reason
        assert "the answer" not in str(outcome.output).replace(reason, "")
