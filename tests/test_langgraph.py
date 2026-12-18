# SPDX-License-Identifier: Apache-2.0
"""What LangGraph adds to a run, and what it must not change of one.

The routes, ends and prompts are held by the conformance fixtures
(`tests.test_conformance`); these are the graph's own: its nodes and state, as
traces show them, and what passes through it, a deadline or an error.
"""

import asyncio
from contextvars import ContextVar
from typing import cast

import pytest
from langchain_core.tracers.base import BaseTracer
from langchain_core.tracers.context import register_configure_hook
from langchain_core.tracers.schemas import Run as Traced
from typing_extensions import override

import waldiez
from tests.clock import on_a_jumping_clock
from tests.conftest import obj, put, read
from tests.scripted import Scripted
from tests.test_agent import REVIEW
from waldiez.engine import Engine, Reply, SpeakRequest
from waldiez.engine.langgraph import LangGraphEngine, State
from waldiez.flow.model import JsonObject

#: What a slow turn takes, past every deadline here.
SLOW = 5.0
#: A deadline that runs out while a slow turn is made.
SHORT = 0.05


def one(*people: str, **conversation: object) -> JsonObject:
    """A flow whose conversation ``c`` goes round ``people``."""
    raw: dict[str, object] = {
        "schema": 1,
        "id": "one",
        "name": "One",
        "agent": {"name": "one", "entry": "c"},
        "participants": {p: {"kind": "llm", "name": p, "prompt": "Speak."} for p in people},
        "conversations": {
            "c": {
                "participants": list(people),
                "start": {"speaker": people[0], "message": "hello"},
                "routing": {"transitions": [], "default": {"kind": "round_robin"}},
                **conversation,
            }
        },
    }
    return cast("JsonObject", raw)


class Slow(Scripted):
    """A runtime whose ``d`` participant never answers in time."""

    @override
    async def speak(self, request: SpeakRequest) -> Reply:
        if request.participant_id == "d":
            await asyncio.sleep(SLOW)
        return await super().speak(request)


class Traces(BaseTracer):
    """A tracer that keeps the name of each run it is told of, and each whole trace."""

    def __init__(self) -> None:
        """A tracer told of nothing yet."""
        super().__init__()
        self.names: list[str] = []
        self.whole: list[Traced] = []

    @override
    def _on_run_create(self, run: Traced) -> None:
        self.names.append(run.name)

    @override
    def _persist_run(self, run: Traced) -> None:
        self.whole.append(run)


#: The tracer of the run being made, found by LangChain as it finds LangSmith's own.
TRACES: ContextVar[Traces | None] = ContextVar("traces", default=None)
register_configure_hook(TRACES, inheritable=True)


async def test_a_trace_shows_each_turn_as_its_speakers_node() -> None:
    runtime = Scripted({"writer": [Reply("v1")], "critic": [Reply("APPROVED")]})
    traces = Traces()
    token = TRACES.set(traces)
    try:
        _ = await LangGraphEngine(waldiez.load(read(REVIEW)).flow, runtime).run({"text": "hi"})
    finally:
        TRACES.reset(token)
    assert traces.names == ["review", "@writer", "@critic"]
    [graph] = traces.whole
    final = cast("State", cast("object", graph.outputs))
    assert [said["text"] for said in final["said"]][1:] == ["v1", "APPROVED"]
    assert (final["turn"], final["ended"]) == (2, {"reason": "approved", "outcome": "success"})


async def test_a_participant_may_have_the_name_of_a_key_of_the_state() -> None:
    people = list(State.__annotations__)
    flow = waldiez.load(one(*people, max_turns=len(people))).flow
    runtime = Scripted({p: [Reply(p)] for p in people})
    _ = await LangGraphEngine(flow, runtime).run({})
    assert [r.participant_id for r in runtime.requests] == people


@pytest.mark.parametrize("cap", [1, 2, 60])
async def test_a_conversation_ends_at_its_turn_cap_not_at_langgraphs(cap: int) -> None:
    flow = waldiez.load(one("a", max_turns=cap)).flow
    runtime = Scripted({"a": [Reply("x")]})
    _ = await LangGraphEngine(flow, runtime, runtime.listen).run({})
    assert len(runtime.requests) == cap
    assert runtime.events[-1].to_json()["reason"] == "max_turns"


@on_a_jumping_clock
async def test_a_deadline_ends_the_graph_and_the_one_it_is_running() -> None:
    raw = one("a", timeout_s=SHORT)
    put(raw, "participants.d", {"kind": "llm", "name": "d", "prompt": "Speak."})
    inner = obj(one("d")["conversations"])["c"]
    put(raw, "conversations.inner", inner)
    to_inner: JsonObject = {"kind": "conversation", "conversation": "inner"}
    put(raw, "conversations.c.routing.default", to_inner)
    flow = waldiez.load(raw).flow
    said: list[list[JsonObject]] = []
    for kind in (Engine, LangGraphEngine):
        runtime = Slow({"a": [Reply("x")]})
        _ = await kind(flow, runtime, runtime.listen).run({})
        said.append([event.to_json() for event in runtime.events])
    assert said[0] == said[1]
    ends = [(e["conversation"], e["reason"]) for e in said[1] if e["event"] == "end"]
    assert ends == [("inner", "timeout"), ("c", "timeout")]
    assert len(asyncio.all_tasks()) == 1  # nothing is left running


async def test_what_a_turn_raises_is_raised_from_the_run() -> None:
    class Down(Scripted):
        @override
        async def speak(self, request: SpeakRequest) -> Reply:
            raise ConnectionError(request.participant_id)

    with pytest.raises(ConnectionError) as raised:
        _ = await LangGraphEngine(waldiez.load(one("a")).flow, Down({})).run({})
    assert raised.value.args == ("a",)
