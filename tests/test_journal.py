# SPDX-License-Identifier: Apache-2.0
"""A run's journal: what its runtime answered, kept and handed back on a replay."""

import random

import pytest
from pydantic import JsonValue
from typing_extensions import override

import waldiez
from tests.conftest import HERE
from tests.scripted import Scripted
from waldiez.engine import (
    ChooseRequest,
    Engine,
    Event,
    Picked,
    Reply,
    SpeakRequest,
    SummaryRequest,
)
from waldiez.engine.journal import (
    Journal,
    JournalMismatchError,
    JournalRuntime,
    reply_json,
    reply_of,
)
from waldiez.flow.model import ByModel, Summary

REVIEW = HERE / "flows" / "review.waldiez"
#: The review's turns when the critic approves the second draft.
TURNS = 4


def test_a_reply_is_kept_as_json_and_read_back_whole() -> None:
    reply = Reply(
        text="v2", value={"n": 2}, handoff="critic", finish=True, tools=("t",), cost_usd=0.5
    )
    assert reply_of(reply_json(reply)) == reply
    assert reply_of({"text": "x", "cost_usd": "free", "handoff": 3}) == Reply(text="x")


def test_a_journal_hands_back_what_it_kept_in_order_and_only_that() -> None:
    journal = Journal()
    assert not journal.replaying
    journal.keep("speak", {"text": "a"})
    journal.keep("choose", "critic")
    again = Journal.from_json(journal.to_json())
    assert (again.replaying, again.step) == (True, 0)
    assert again.next("speak") == {"text": "a"}
    with pytest.raises(JournalMismatchError, match="step 1 of the journal is a choose, but"):
        _ = again.next("summarize")
    assert again.next("choose") == "critic"
    assert (again.replaying, again.step) == (False, 2)


@pytest.mark.parametrize("bad", [{}, [1], [{"speak": 1, "choose": 2}], [{"guess": 1}]])
def test_a_journal_that_is_not_one_is_refused(bad: JsonValue) -> None:
    with pytest.raises(ValueError, match="a journal is a list"):
        _ = Journal.from_json(bad)


class Counting(Scripted):
    """The scripted runtime, counting what it was asked (a replay asks it nothing)."""

    asked: int = 0

    @override
    async def speak(self, request: SpeakRequest) -> Reply:
        self.asked += 1
        return await super().speak(request)


async def test_a_run_replayed_from_its_journal_ends_the_same_without_asking() -> None:
    flow = waldiez.load(REVIEW).flow
    script = {
        "writer": [Reply("v1"), Reply("v2")],
        "critic": [Reply("too long"), Reply("APPROVED")],
    }
    live = Counting(script)
    journal = Journal()
    saves: list[int] = []
    runtime = JournalRuntime(live, journal, lambda: saves.append(len(journal.entries)))
    seeded = random.Random(1)  # noqa: S311 - seeded
    first = await Engine(flow, runtime, rng=seeded).run({"text": "a draft"})
    assert live.asked == len(journal.entries) == len(saves) == TURNS

    events: list[Event] = []

    async def heard(event: Event) -> None:
        events.append(event)

    idle = Counting({})
    replay = JournalRuntime(idle, Journal.from_json(journal.to_json()))
    reseeded = random.Random(1)  # noqa: S311 - seeded
    again = await Engine(flow, replay, heard, rng=reseeded).run({"text": "a draft"})
    assert again == first
    assert idle.asked == 0
    # each turn's start and the turn, the end and the run's done, as the first run told them
    assert len(events) == 2 * TURNS + 2


async def test_choices_and_summaries_are_kept_too() -> None:
    journal = Journal()
    inner = Scripted({}, picks={"model:fast": ["critic"]})
    runtime = JournalRuntime(inner, journal)
    choose = ChooseRequest("c", ("writer", "critic"), ByModel(model="fast"), {}, None, (), {})
    assert await runtime.choose(choose) == Picked("critic")
    summary = SummaryRequest("c", Summary(), (), {})
    said = await runtime.summarize(summary)
    replay = JournalRuntime(Scripted({}), Journal.from_json(journal.to_json()))
    assert replay.replaying
    assert await replay.choose(choose) == Picked("critic")
    assert await replay.summarize(summary) == said
    assert not replay.replaying
