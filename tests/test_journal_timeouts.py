# SPDX-License-Identifier: Apache-2.0
"""A run whose conversations ran out of time, replayed: each ends at the step it first did."""

import asyncio
import copy
from collections.abc import Awaitable, Callable

import pytest
from pydantic import JsonValue
from typing_extensions import override

import waldiez
from tests.scripted import Scripted
from waldiez.engine import Engine, Event, Reply, SpeakRequest, SummaryRequest, Written
from waldiez.engine.journal import Journal, JournalRuntime, replay
from waldiez.engine.runtime import TimedOut
from waldiez.flow.model import Flow, JsonObject

#: Long enough for a scripted turn, short enough to wait for.
SOON = 0.05


def flow_of(conversations: JsonObject, *sequence: str) -> Flow:
    """A flow of three who talk, with these conversations run in this order."""
    document: JsonObject = {
        "schema": 1,
        "id": "timed",
        "name": "Timed",
        "models": {"default": {"provider": "system"}},
        "participants": {p: {"kind": "llm", "name": p, "prompt": p} for p in ("a", "b", "c")},
        "conversations": conversations,
        "agent": {"name": "timed", "entry": sequence[0], "then": list(sequence[1:])},
    }
    return waldiez.load(document).flow


def talk(who: str, **more: JsonValue) -> JsonObject:
    """A conversation ``who`` has alone, for two turns."""
    alone: JsonObject = {
        "participants": [who],
        "start": {"speaker": who, "message": "go"},
        "routing": {"default": {"kind": "stay"}},
        "max_turns": 2,
    }
    return alone | more


class Slow(Scripted):
    """The scripted runtime, where what is named in ``stuck`` is never answered."""

    stuck: tuple[str, ...] = ()
    asked: int = 0

    @override
    async def speak(self, request: SpeakRequest) -> Reply:
        self.asked += 1
        if request.participant_id in self.stuck:
            await asyncio.sleep(60)
        return Reply(text=f"{request.participant_id} in {request.conversation}")

    @override
    async def summarize(self, request: SummaryRequest) -> Written:
        self.asked += 1
        if "summary" in self.stuck:
            await asyncio.sleep(60)
        return Written("in short")


async def both(flow: Flow, stuck: tuple[str, ...]) -> tuple[list[Event], list[Event], Journal]:
    """The events of a run, and of its replay from its journal as saved, which asks no one."""
    first: list[Event] = []
    again: list[Event] = []
    journal = Journal()
    slow = Slow({})
    slow.stuck = stuck
    _ = await Engine(flow, JournalRuntime(slow, journal), _into(first)).run({})
    kept = Journal.from_json(copy.deepcopy(journal.to_json()))
    _ = await Engine(flow, replay(kept), _into(again)).run({})
    assert not kept.replaying
    return first, again, journal


def _into(events: list[Event]) -> Callable[[Event], Awaitable[None]]:
    async def listen(event: Event) -> None:
        events.append(event)

    return listen


async def test_the_turns_after_a_timeout_stay_with_who_took_them() -> None:
    flow = flow_of({"one": talk("a", timeout_s=SOON), "two": talk("b")}, "one", "two")
    first, again, journal = await both(flow, ("a",))
    assert again == first
    assert [next(iter(entry)) for entry in journal.entries] == ["timeout", "speak", "speak"]


async def test_a_conversation_cut_off_by_the_one_that_called_it_is_cut_off_again() -> None:
    call: JsonObject = {"default": {"kind": "conversation", "conversation": "inner"}}
    flow = flow_of(
        {
            "outer": talk("a", timeout_s=SOON, routing=call),
            "inner": talk("b", timeout_s=30),
            "after": talk("c"),
        },
        "outer",
        "after",
    )
    first, again, _ = await both(flow, ("b",))
    assert again == first


async def test_a_summary_that_took_too_long_is_not_written_by_a_replay_either() -> None:
    summed: JsonObject = {"from": "summary", "summary": {}}
    flow = flow_of({"one": talk("a", timeout_s=SOON, result=summed)}, "one")
    first, again, journal = await both(flow, ("summary",))
    assert again == first
    assert journal.entries[-1] == {
        "timeout": {"conversation": "one", "depth": 0, "summary": True},
    }


async def test_a_timeout_just_before_an_end_is_still_how_it_ended() -> None:
    # It ran out while the last turn was being told: nothing more was asked.
    flow = flow_of({"one": talk("a"), "two": talk("b")}, "one", "two")
    turns: list[JsonValue] = [{"speak": {"text": "x"}}, {"speak": {"text": "y"}}]
    ran_out: JsonObject = {"timeout": {"conversation": "one", "depth": 0, "summary": False}}
    events: list[Event] = []
    journal = Journal.from_json([*turns, ran_out, *turns])
    _ = await Engine(flow, replay(journal), _into(events)).run({})
    ends = [e.to_json()["reason"] for e in events if e.to_json()["event"] == "end"]
    assert ends == ["timeout", "max_turns"]


def test_a_timeout_during_a_replay_drops_what_was_kept_after_it() -> None:
    journal = Journal.from_json([{"speak": {"text": "x"}}, {"speak": {"text": "y"}}])
    _ = journal.next("speak")
    journal.keep_timeout(TimedOut("one", 0))
    assert not journal.replaying
    assert [next(iter(entry)) for entry in journal.entries] == ["speak", "timeout"]


async def test_a_summary_s_timeout_is_not_taken_for_another_conversation_s() -> None:
    summed: JsonObject = {"from": "summary", "summary": {}}
    flow = flow_of({"one": talk("a", result=summed)}, "one")
    other: JsonObject = {"timeout": {"conversation": "two", "depth": "?", "summary": True}}
    journal = Journal.from_json([{"speak": {"text": "x"}}, {"speak": {"text": "y"}}, other])
    with pytest.raises(Exception, match="two timed out here"):
        _ = await Engine(flow, replay(journal)).run({})
