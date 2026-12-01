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
    TurnFailedError,
    Written,
)
from waldiez.engine.journal import (
    Journal,
    JournalMismatchError,
    JournalRuntime,
    replay,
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


#: Who does not answer when a `Failing` runtime is asked to pick, or to summarize.
PICKER = "editor"
SUMMARIZER = "summarizer"


class Failing(Scripted):
    """The scripted runtime, where the critic, a pick and a summary all go unanswered."""

    @override
    async def speak(self, request: SpeakRequest) -> Reply:
        if request.participant_id == "critic":
            failed = TurnFailedError.no_answer("critic", None)
            failed.cost_usd = 0.25
            raise failed
        return await super().speak(request)

    @override
    async def choose(self, request: ChooseRequest) -> Picked:
        del request  # no one picks
        raise TurnFailedError.no_answer(PICKER, 5)

    @override
    async def summarize(self, request: SummaryRequest) -> Written:
        del request  # no one summarizes
        raise TurnFailedError.no_answer(SUMMARIZER, None)


async def test_a_run_that_failed_replays_to_the_same_failure() -> None:
    flow = waldiez.load(REVIEW).flow
    journal = Journal()
    live = JournalRuntime(Failing({"writer": [Reply("v1")]}), journal)
    first = await Engine(flow, live, rng=random.Random(1)).run({"text": "a draft"})  # noqa: S311
    assert first.failure is not None
    assert journal.entries[-1] == {"speak": {"failed": "critic did not answer", "cost_usd": 0.25}}
    again = await Engine(flow, replay(journal), rng=random.Random(1)).run({"text": "a draft"})  # noqa: S311
    assert again == first


async def test_a_failed_pick_or_summary_is_kept_and_raised_again() -> None:
    journal = Journal()
    runtime = JournalRuntime(Failing({}), journal)
    choose = ChooseRequest("c", ("writer", "critic"), ByModel(model="fast"), {}, None, (), {})
    summary = SummaryRequest("c", Summary(), (), {})
    with pytest.raises(TurnFailedError, match="editor did not answer within 5s"):
        _ = await runtime.choose(choose)
    with pytest.raises(TurnFailedError, match="summarizer did not answer"):
        _ = await runtime.summarize(summary)
    again = replay(journal)
    with pytest.raises(TurnFailedError, match="editor did not answer within 5s"):
        _ = await again.choose(choose)
    with pytest.raises(TurnFailedError, match="summarizer did not answer") as failed:
        _ = await again.summarize(summary)
    assert failed.value.cost_usd == 0.0
    assert not again.replaying
