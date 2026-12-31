# SPDX-License-Identifier: Apache-2.0
"""The routing core's ends, choices and sub-conversations, beyond the conformance fixtures."""

import asyncio
import random
from dataclasses import dataclass, field

import pytest
from pydantic import JsonValue
from typing_extensions import override

import waldiez
from tests.clock import on_a_jumping_clock
from tests.conftest import put
from tests.scripted import Scripted
from waldiez.engine import (
    DEFAULT_MAX_TURNS,
    EndEvent,
    Engine,
    FlowOutcome,
    Reply,
    SpeakRequest,
    SummaryRequest,
    TurnEvent,
    TurnFailedError,
    Written,
)
from waldiez.engine.ag2 import Ag2Engine
from waldiez.engine.langgraph import LangGraphEngine
from waldiez.flow.model import JsonObject

R = Reply
ROUND: JsonObject = {"default": {"kind": "round_robin"}}


def flow_of(conversations: JsonObject, **agent: JsonValue) -> JsonObject:
    """A flow whose participants are every id its conversations name."""
    pids: list[str] = []
    for conv in conversations.values():
        assert isinstance(conv, dict)
        listed = conv["participants"]
        assert isinstance(listed, list)
        pids += [str(p) for p in listed if p not in pids]
    return {
        "schema": 1,
        "id": "t",
        "name": "t",
        "participants": {
            p: {"kind": "llm", "name": p, "prompt": "-", "description": f"{p}."} for p in pids
        },
        "conversations": conversations,
        "agent": {"name": "t", "entry": next(iter(conversations)), **agent},
    }


def conv(participants: list[str], routing: JsonValue = None, **more: JsonValue) -> JsonObject:
    first = participants[0]
    return {
        "participants": list[JsonValue](participants),
        "start": {"speaker": first, "message": "{input.text}"},
        "routing": routing if routing is not None else {},
        **more,
    }


async def run(
    flow: JsonObject, runtime: Scripted, flow_input: JsonObject | None = None
) -> tuple[FlowOutcome, list[JsonObject]]:
    loaded = waldiez.load(flow).flow
    engine = Engine(loaded, runtime, runtime.listen, random.Random(0))  # noqa: S311 - seeded
    outcome = await engine.run(flow_input if flow_input is not None else {"text": "go"})
    return outcome, [e.to_json() for e in runtime.events]


def last_end(events: list[JsonObject]) -> JsonObject:
    return [e for e in events if e["event"] == "end"][-1]


def ends(events: list[JsonObject]) -> list[tuple[JsonValue, JsonValue, JsonValue]]:
    return [(e["conversation"], e["reason"], e["outcome"]) for e in events if e["event"] == "end"]


def speakers(events: list[JsonObject]) -> list[JsonValue]:
    return [e["speaker"] for e in events if e["event"] == "turn"]


# ── how conversations end ─────────────────────────────────────────────────────


async def test_a_conversation_without_max_turns_stops_at_the_default() -> None:
    flow = flow_of({"c": conv(["a", "b"], {"default": {"kind": "round_robin"}})})
    _, events = await run(flow, Scripted({"a": [R("a")], "b": [R("b")]}))
    assert len(speakers(events)) == DEFAULT_MAX_TURNS
    assert ends(events) == [("c", "max_turns", "success")]


@pytest.mark.parametrize("kind", [Engine, Ag2Engine, LangGraphEngine])
async def test_out_of_turns_is_a_failure_where_the_conversation_says_so(kind: type[Engine]) -> None:
    first = conv(["a", "b"], ROUND, max_turns=3, max_turns_outcome="failure")
    flow = flow_of({"c": first, "after": conv(["b"])}, then=["after"])
    runtime = Scripted({"a": [R("a")], "b": [R("b")]})
    outcome = await kind(waldiez.load(flow).flow, runtime, runtime.listen).run({"text": "go"})
    events = [e.to_json() for e in runtime.events]
    assert speakers(events) == ["a", "b", "a"]
    assert ends(events) == [("c", "max_turns", "failure")]  # what comes after it does not run
    assert outcome.output == {"error": {"conversation": "c", "reason": "max_turns"}}


@dataclass
class Slow(Scripted):
    @override
    async def speak(self, request: SpeakRequest) -> Reply:
        await asyncio.sleep(1)
        return await super().speak(request)


@on_a_jumping_clock
async def test_timeout_ends_a_conversation_as_a_success() -> None:
    flow = flow_of({"c": conv(["a"], {"default": {"kind": "stay"}}, timeout_s=0.01)})
    outcome, events = await run(flow, Slow({"a": [R("a")]}))
    assert ends(events) == [("c", "timeout", "success")]
    assert outcome.result == ""  # nobody finished a turn


@dataclass
class SlowSummary(Scripted):
    """A runtime whose summaries take long, or raise a timeout of their own."""

    raises: bool = False

    @override
    async def summarize(self, request: SummaryRequest) -> Written:
        if self.raises:
            raise TimeoutError
        await asyncio.sleep(1)
        return await super().summarize(request)


@on_a_jumping_clock
async def test_a_summary_is_bounded_by_its_conversations_timeout() -> None:
    summed: JsonValue = {"from": "summary", "summary": {}}
    flow = flow_of({"c": conv(["a"], max_turns=1, timeout_s=0.05, result=summed)})
    outcome, events = await run(flow, SlowSummary({"a": [R("a")]}))
    assert ends(events) == [("c", "the summary took longer than timeout_s", "failure")]
    assert last_end(events)["result"] == ""
    assert outcome.failure is not None
    with pytest.raises(TimeoutError):  # the runtime's own, not the deadline: it goes on
        _ = await run(flow, SlowSummary({"a": [R("a")]}, raises=True))


@dataclass
class SlowFor(Scripted):
    """A runtime in which only the participants of ``slow`` take long."""

    slow: tuple[str, ...] = ()

    @override
    async def speak(self, request: SpeakRequest) -> Reply:
        if request.participant_id in self.slow:
            await asyncio.sleep(1)
        return await super().speak(request)


@on_a_jumping_clock
async def test_a_callers_timeout_ends_the_sub_conversations_it_cut_off() -> None:
    flow = flow_of(
        {
            "outer": conv(["a"], {"default": {"kind": "conversation", "conversation": "mid"}}),
            "mid": conv(["b"], {"default": {"kind": "conversation", "conversation": "inner"}}),
            "inner": conv(["c"], {"default": {"kind": "stay"}}),
        }
    )
    put(flow, "conversations.outer.timeout_s", 0.05)
    script = {"a": [R("a")], "b": [R("b")], "c": [R("c")]}
    outcome, events = await run(flow, SlowFor(script, slow=("c",)))
    assert [e["event"] for e in events][-5:] == ["speaking", "end", "end", "end", "done"]
    assert ends(events) == [
        ("inner", "timeout", "success"),
        ("mid", "timeout", "success"),
        ("outer", "timeout", "success"),
    ]
    assert [e["depth"] for e in events if e["event"] == "end"] == [2, 1, 0]
    assert outcome.result == "a"


@dataclass
class Failing(Scripted):
    """A runtime whose turns raise ``raised``."""

    raised: Exception = field(default_factory=lambda: TurnFailedError("b is away"))

    @override
    async def speak(self, request: SpeakRequest) -> Reply:
        raise self.raised


async def test_a_turn_the_runtime_cannot_make_fails_the_conversation() -> None:
    flow = flow_of({"c": conv(["a"], {"default": {"kind": "stay"}})})
    outcome, events = await run(flow, Failing({}))
    assert ends(events) == [("c", "b is away", "failure")]
    assert outcome.output == {"error": {"conversation": "c", "reason": "b is away"}}


async def test_a_failed_turn_began_but_was_never_taken() -> None:
    flow = flow_of({"c": conv(["a"], {"default": {"kind": "stay"}})})
    _, events = await run(flow, Failing({}))
    assert [e["event"] for e in events] == ["speaking", "end", "done"]
    assert events[0] == {
        "event": "speaking",
        "conversation": "c",
        "depth": 0,
        "turn": 1,
        "speaker": "a",
        "cost_usd": 0.0,
    }
    assert events[-1] == {
        "event": "done",
        "outcome": "failure",
        "conversation": "c",
        "reason": "b is away",
        "output": {"error": {"conversation": "c", "reason": "b is away"}},
        "total_cost_usd": 0.0,
    }


async def test_a_run_is_done_when_its_last_conversation_ends() -> None:
    flow = flow_of(
        {
            "one": conv(["a"], max_turns=1),
            "two": conv(["b"], {"default": {"kind": "terminate", "reason": "said"}}),
        },
        then=["two"],
    )
    _, events = await run(flow, Scripted({"a": [R("a")], "b": [R("b")]}))
    kinds = [e["event"] for e in events]
    assert kinds == ["speaking", "turn", "end", "speaking", "turn", "end", "done"]
    assert events[-1] == {
        "event": "done",
        "outcome": "success",
        "conversation": "two",
        "reason": "said",
        "output": {"result": "b"},
        "total_cost_usd": 0.0,
    }


async def test_a_turns_own_timeout_is_not_the_conversations() -> None:
    flow = flow_of({"c": conv(["a"], {"default": {"kind": "stay"}}, timeout_s=60)})
    with pytest.raises(TimeoutError):
        _ = await run(flow, Failing({}, raised=TimeoutError()))


async def test_terminate_without_a_reason_and_a_failure_stops_the_sequence() -> None:
    flow = flow_of(
        {
            "one": conv(["a"], {"default": {"kind": "terminate"}}),
            "two": conv(["b"], {"default": {"kind": "terminate", "outcome": "failure"}}),
            "three": conv(["a"]),
        },
        then=["two", "three"],
    )
    outcome, events = await run(flow, Scripted({"a": [R("a")], "b": [R("b")]}))
    assert ends(events) == [("one", "terminate", "success"), ("two", "terminate", "failure")]
    assert outcome.failure is not None
    assert outcome.output == {"error": {"conversation": "two", "reason": "terminate"}}
    assert outcome.results == {"one": "a"}


async def test_a_handoff_not_offered_and_a_finish_not_allowed_fail() -> None:
    flow = flow_of({"c": conv(["a", "b"])})
    put(flow, "participants.a.handoffs", {"to": ["b"]})
    outcome, events = await run(flow, Scripted({"a": [R("x", handoff="z")], "b": [R("b")]}))
    assert ends(events) == [("c", "a handed off to 'z', which is not offered here", "failure")]
    assert outcome.result is None
    _, events = await run(flow, Scripted({"a": [R("x", finish=True)], "b": [R("b")]}))
    assert ends(events) == [("c", "a finished, which it may not", "failure")]


async def test_handoffs_are_offered_only_inside_the_conversation() -> None:
    flow = flow_of({"c": conv(["a", "b"]), "d": conv(["e"])})
    put(flow, "participants.a.handoffs", {"to": ["b", "e"], "finish": True})
    runtime = Scripted({"a": [R("x", finish=True)], "b": [R("b")]})
    _ = await run(flow, runtime)
    assert runtime.requests[0].handoffs == ("b",)
    assert runtime.requests[0].can_finish


# ── targets ───────────────────────────────────────────────────────────────────


async def test_initiator() -> None:
    to_c: JsonObject = {"kind": "participant", "participant": "c"}
    routing: JsonObject = {
        "transitions": [
            {"id": "go", "when": {"kind": "from", "participant": "a"}, "then": to_c},
            {
                "id": "back",
                "when": {"kind": "from", "participant": "c"},
                "then": {"kind": "initiator"},
            },
        ]
    }
    flow = flow_of({"x": conv(["a", "b", "c"], routing, max_turns=4)})
    _, events = await run(flow, Scripted({"a": [R("a")], "b": [R("b")], "c": [R("c")]}))
    assert speakers(events) == ["a", "c", "a", "c"]


async def test_stay() -> None:
    flow = flow_of({"x": conv(["a", "b"], {"default": {"kind": "stay"}}, max_turns=2)})
    _, events = await run(flow, Scripted({"a": [R("a")], "b": [R("b")]}))
    assert speakers(events) == ["a", "a"]


async def test_choose_at_random_by_a_participant_and_a_bad_pick() -> None:
    choose_random: JsonObject = {"kind": "choose", "among": ["b", "c"], "by": {"random": True}}
    flow = flow_of({"x": conv(["a", "b", "c"], {"default": choose_random}, max_turns=3)})
    _, events = await run(flow, Scripted({"a": [R("a")], "b": [R("b")], "c": [R("c")]}))
    assert set(speakers(events)[1:]) <= {"b", "c"}

    by_chair: JsonObject = {"kind": "choose", "among": ["b"], "by": {"participant": "a"}}
    flow = flow_of({"x": conv(["a", "b"], {"default": by_chair}, max_turns=2)})
    picks = {"participant:a": ["b"]}
    _, events = await run(flow, Scripted({"a": [R("a")], "b": [R("b")]}, picks))
    assert speakers(events) == ["a", "b"]

    _, events = await run(flow, Scripted({"a": [R("a")], "b": [R("b")]}, {"participant:a": ["z"]}))
    assert ends(events) == [("x", "the choice picked 'z', not one of ['b']", "failure")]


async def test_a_failing_sub_conversation_fails_its_caller() -> None:
    fail: JsonObject = {"kind": "terminate", "reason": "no", "outcome": "failure"}
    call: JsonObject = {"kind": "conversation", "conversation": "inner"}
    flow = flow_of(
        {
            "outer": conv(["a"], {"default": call}),
            "inner": conv(["b"], {"default": fail}),
        }
    )
    _, events = await run(flow, Scripted({"a": [R("a")], "b": [R("b")]}))
    assert ends(events) == [("inner", "no", "failure"), ("outer", "inner: no", "failure")]


async def test_return_to_and_writes_of_a_sub_conversation() -> None:
    call: JsonObject = {
        "kind": "conversation",
        "conversation": "inner",
        "message": "about {last.text}",
        "writes": "found",
        "return_to": {"kind": "terminate", "reason": "done"},
    }
    flow = flow_of({"outer": conv(["a"], {"default": call}), "inner": conv(["b"], max_turns=1)})
    runtime = Scripted({"a": [R("a")], "b": [R("b")]})
    _, events = await run(flow, runtime)
    assert runtime.requests[1].history[0].text == "about a"
    outer_end = last_end(events)
    assert (outer_end["reason"], outer_end["context"]) == ("done", {"found": "b"})


# ── conditions and context ────────────────────────────────────────────────────


async def test_tool_called_case_sensitive_text_and_context_paths() -> None:
    routing: JsonObject = {
        "transitions": [
            {
                "id": "tool",
                "priority": 3,
                "when": {"kind": "tool_called", "tool": "ping"},
                "then": {"kind": "terminate", "reason": "pinged"},
            },
            {
                "id": "exact",
                "priority": 2,
                "when": {"kind": "text_contains", "text": "DONE", "case_sensitive": True},
                "then": {"kind": "terminate", "reason": "exact"},
            },
            {
                "id": "path",
                "priority": 1,
                "when": {"kind": "context_equals", "key": "v.ok", "value": None},
                "then": {"kind": "terminate", "reason": "missing is not null"},
            },
        ],
        "default": {"kind": "stay"},
    }
    flow = flow_of({"x": conv(["a"], routing, max_turns=3)})
    put(flow, "tools", {"ping": {"kind": "registered", "name": "ping"}})
    put(flow, "participants.a.writes", "v")
    put(flow, "conversations.x.context", {"v": {"ok": 1}})  # then a writes text over it
    script = {"a": [R("done"), R("DONE"), R("-")]}
    _, events = await run(flow, Scripted(script))
    assert ends(events) == [("x", "exact", "success")]
    script = {"a": [R("x", tools=("ping",))]}
    _, events = await run(flow, Scripted(script))
    assert ends(events) == [("x", "pinged", "success")]


async def test_set_renders_typed_values_before_the_target() -> None:
    routing: JsonObject = {
        "transitions": [
            {
                "id": "t",
                "when": {"kind": "always"},
                "set": {"n": "{input.n}", "who": "by {last.speaker}"},
                "then": {"kind": "terminate"},
            }
        ]
    }
    flow = flow_of({"x": conv(["a"], routing)})
    _, events = await run(flow, Scripted({"a": [R("a")]}), {"text": "go", "n": 3})
    assert last_end(events)["context"] == {"n": 3, "who": "by a"}


async def test_last_names_who_spoke_last_not_who_speaks_now() -> None:
    flow = flow_of({"x": conv(["a", "b"], {"default": {"kind": "round_robin"}}, max_turns=2)})
    runtime = Scripted({"a": [R("from a")], "b": [R("from b")]})
    _ = await run(flow, runtime)
    assert runtime.requests[1].participant_id == "b"
    assert runtime.requests[1].names["last"] == {"text": "from a", "speaker": "a"}


async def test_a_structured_value_is_what_writes_stores() -> None:
    flow = flow_of({"x": conv(["a"], max_turns=1)})
    put(flow, "participants.a.writes", "v")
    _, events = await run(flow, Scripted({"a": [R('{"ok": true}', value={"ok": True})]}))
    assert last_end(events)["context"] == {"v": {"ok": True}}


# ── results and output ────────────────────────────────────────────────────────


async def test_results_summary_and_output() -> None:
    flow = flow_of(
        {
            "first": conv(
                ["a", "b"],
                {"default": {"kind": "round_robin"}},
                max_turns=3,
                result={"from": "participant", "participant": "b"},
            ),
            "second": conv(["a"], max_turns=1, result={"from": "summary", "summary": {}}),
        },
        then=["second"],
        output={"id": "{input.n}", "first": "{results.first}", "text": "{result}"},
    )
    outcome, _ = await run(
        flow, Scripted({"a": [R("a")], "b": [R("b1"), R("b2")]}), {"text": "go", "n": 7}
    )
    assert outcome.results == {"first": "b1", "second": "<summary of 1 turns>"}
    assert outcome.output == {"id": 7, "first": "b1", "text": "<summary of 1 turns>"}


async def test_a_participant_result_with_no_turn_of_theirs_is_empty() -> None:
    flow = flow_of(
        {"x": conv(["a", "b"], max_turns=1, result={"from": "participant", "participant": "b"})}
    )
    outcome, _ = await run(flow, Scripted({"a": [R("a")], "b": [R("b")]}))
    assert outcome.result == ""


async def test_events_are_optional() -> None:
    flow = waldiez.load(flow_of({"x": conv(["a"], max_turns=1)})).flow
    outcome = await Engine(flow, Scripted({"a": [R("a")]})).run({"text": "go"})
    assert outcome.result == "a"


def test_events_serialize() -> None:
    turn = TurnEvent("c", 0, 1, "a", "hi", 0.5)
    end = EndEvent("c", 0, "finish", "success", "hi", {"k": 1})
    assert turn.to_json()["cost_usd"] == pytest.approx(0.5)
    assert end.to_json()["context"] == {"k": 1}


async def test_context_equals_compares_as_json() -> None:
    routing: JsonObject = {
        "transitions": [
            {
                "id": "t",
                "when": {"kind": "context_equals", "key": "flag", "value": 1},
                "then": {"kind": "terminate", "reason": "matched"},
            }
        ],
        "default": {"kind": "terminate", "reason": "no match"},
    }
    flow = flow_of({"x": conv(["a"], routing, context={"flag": True})})
    _, events = await run(flow, Scripted({"a": [R("a")]}))
    assert ends(events) == [("x", "no match", "success")]  # true is not 1


async def test_a_run_leaves_the_flow_s_own_context_to_the_next_run() -> None:
    raw = flow_of({"c": conv(["a"], max_turns=1, context={"who": ""})})
    put(raw, "participants.a.writes", "who")
    flow = waldiez.load(raw).flow
    outcome = await Engine(flow, Scripted({"a": [R("Jane")]})).run({"text": "hi"})
    assert outcome.failure is None
    assert flow.conversations["c"].context == {"who": ""}
