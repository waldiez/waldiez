# SPDX-License-Identifier: Apache-2.0
"""What a run spent, as its events say it: each event what was spent since the one before.

A pick's cost comes on the ``speaking`` it leads to, a turn's on its ``turn``,
and a summary's, a failed turn's or a refused reply's on the ``end``; ``done``
gives the run's total, the sum of all of them.
"""

from dataclasses import dataclass

import pytest
from pydantic import JsonValue
from typing_extensions import override

from tests.scripted import Scripted
from tests.test_engine import conv, flow_of, run
from waldiez.engine import (
    ChooseRequest,
    Picked,
    Reply,
    SpeakRequest,
    SummaryRequest,
    TurnFailedError,
    Written,
)
from waldiez.flow.model import JsonObject

#: What each kind of call costs here, apart so each lands where it should.
TURN, PICK, SUMMARY, FAILED = 1.0, 0.5, 0.25, 2.0


@dataclass
class Paying(Scripted):
    """The scripted runtime, charging for every pick and summary."""

    @override
    async def choose(self, request: ChooseRequest) -> Picked:
        picked = await super().choose(request)
        return Picked(picked.id, PICK)

    @override
    async def summarize(self, request: SummaryRequest) -> Written:
        written = await super().summarize(request)
        return Written(written.text, SUMMARY)


def costs(events: list[JsonObject]) -> list[tuple[object, object]]:
    return [(e["event"], e.get("cost_usd", e.get("total_cost_usd"))) for e in events]


def chosen(**more: JsonValue) -> JsonObject:
    by: JsonObject = {"kind": "choose", "among": ["a", "b"], "by": {"model": "fast"}}
    flow = flow_of({"c": conv(["a", "b"], {"default": by}, max_turns=2, **more)})
    flow["models"] = {"fast": {"provider": "system"}}
    return flow


async def test_picks_turns_and_a_summary_each_come_where_they_were_spent() -> None:
    flow = chosen(result={"from": "summary", "summary": {}})
    turn = Reply("said", cost_usd=TURN)
    runtime = Paying({"a": [turn], "b": [turn]}, picks={"model:fast": ["b", "a"]})
    _, events = await run(flow, runtime)
    assert costs(events) == [
        ("speaking", 0.0),
        ("turn", TURN),
        ("speaking", PICK),  # choosing b
        ("turn", TURN),
        ("end", PICK + SUMMARY),  # choosing a, which the turn cap then ends, and the summary
        ("done", 2 * TURN + 2 * PICK + SUMMARY),
    ]


class Failing(Scripted):
    """A runtime whose turn fails after attempts that cost ``FAILED``."""

    @override
    async def speak(self, request: SpeakRequest) -> Reply:
        msg = "never matched"
        raise TurnFailedError(msg, cost_usd=FAILED)


async def test_a_failed_turn_is_paid_for_on_its_conversations_end() -> None:
    _, events = await run(flow_of({"c": conv(["a"])}), Failing({}))
    assert costs(events) == [("speaking", 0.0), ("end", FAILED), ("done", FAILED)]


@pytest.mark.parametrize(
    "reply",
    [Reply("x", handoff="b", cost_usd=TURN), Reply("x", finish=True, cost_usd=TURN)],
    ids=["handoff not offered", "finish not allowed"],
)
async def test_a_reply_the_core_refuses_is_paid_for_on_the_end(reply: Reply) -> None:
    _, events = await run(flow_of({"c": conv(["a", "b"])}), Scripted({"a": [reply]}))
    assert costs(events) == [("speaking", 0.0), ("end", TURN), ("done", TURN)]


async def test_a_pick_that_fails_is_paid_for_on_the_end() -> None:
    class NoPick(Scripted):
        @override
        async def choose(self, request: ChooseRequest) -> Picked:
            msg = "never picked"
            raise TurnFailedError(msg, cost_usd=FAILED)

    _, events = await run(chosen(), NoPick({"a": [Reply("said")]}))
    assert costs(events) == [
        ("speaking", 0.0),
        ("turn", 0.0),
        ("end", FAILED),
        ("done", FAILED),
    ]


async def test_a_pick_the_core_refuses_is_paid_for_on_the_end() -> None:
    runtime = Paying({"a": [Reply("said")]}, picks={"model:fast": ["nobody"]})
    _, events = await run(chosen(), runtime)
    assert costs(events) == [
        ("speaking", 0.0),
        ("turn", 0.0),
        ("end", PICK),
        ("done", PICK),
    ]
